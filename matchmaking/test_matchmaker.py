import threading
from datetime import UTC, datetime, timedelta
from math import factorial, prod, sqrt
from unittest import mock, skipUnless

import time_machine
from django.core.exceptions import ValidationError
from django.db import DatabaseError, connection, transaction
from django.test import SimpleTestCase, TestCase, TransactionTestCase
from django.test.utils import CaptureQueriesContext
from django.utils import timezone

from matchmaking import matchmaker
from matchmaking.api.testing import make_match, make_queue, make_user
from matchmaking.matchmaker import (
    HANDICAP_MU,
    HANDICAP_SIGMA,
    KEEP_ALIVE_TIME,
    MAX_WAIT_TIME,
    MODEL,
    TICKET_EXPIRY,
    Player,
    _combine_copies,
    best_split,
    create_scores,
    expire_tickets,
    fairness,
    find_match,
    format_key,
    handicapped_sizes,
    lock_handicaps,
    rate,
    required_wait,
    splits,
    tick,
    update_ratings,
)
from matchmaking.models import FormatHandicap, Game, Match, Queue, Rating, Score, Ticket
from matchmaking.ratings import DEFAULT_MU, DEFAULT_SIGMA

NEW = (DEFAULT_MU, DEFAULT_SIGMA)
NEW_HANDICAP = (HANDICAP_MU, HANDICAP_SIGMA)
NOW = datetime(2026, 11, 1, 12, 0, tzinfo=UTC)


class ExpectedValuesTestCase(SimpleTestCase):
    """
    Ratings compared with fixed values from openskill 6.2.0, so that a change
    in the library's results, such as its handling of ties, fails a test.
    """

    def assertSkills(self, actual, expected):
        self.assertEqual(len(actual), len(expected))
        for (mu, sigma), (expected_mu, expected_sigma) in zip(actual, expected, strict=True):
            self.assertAlmostEqual(mu, expected_mu, places=6)
            self.assertAlmostEqual(sigma, expected_sigma, places=6)

    def assertTeams(self, actual, expected):
        self.assertEqual(len(actual), len(expected))
        for team, expected_team in zip(actual, expected, strict=True):
            self.assertSkills(team, expected_team)


class RateTests(ExpectedValuesTestCase):
    def test_model_options(self):
        self.assertEqual((MODEL.mu, MODEL.sigma), NEW)
        self.assertEqual((MODEL.beta, MODEL.tau), (25 / 6, 25 / 300))
        self.assertEqual(MODEL.margin, 0.0)
        self.assertFalse(MODEL.limit_sigma)
        self.assertFalse(MODEL.balance)

    def test_one_against_one(self):
        teams, handicaps = rate([[NEW], [NEW]], [11, 7])
        self.assertTeams(teams, [[(27.635389, 8.065901)], [(22.364611, 8.065901)]])
        self.assertEqual(handicaps, {})

    def test_two_against_two(self):
        teams, _ = rate([[NEW, NEW], [NEW, NEW]], [6, 3])
        self.assertTeams(teams, [[(26.964295, 8.177963)] * 2, [(23.035705, 8.177963)] * 2])

    def test_score_margin_doesnt_count(self):
        close, _ = rate([[NEW], [NEW]], [11, 10])
        clear, _ = rate([[NEW], [NEW]], [11, 0])
        self.assertEqual(close, clear)

    def test_two_team_tie(self):
        # The better player loses a little and the new one gains
        teams, _ = rate([[(30.0, 4.0)], [NEW]], [5, 5])
        self.assertTeams(teams, [[(29.836339, 3.977713)], [(25.710098, 7.887145)]])

    def test_three_teams_with_a_tie(self):
        # Team 1 wins; teams 0 and 2 tie for second
        teams, _ = rate([[(30.0, 4.0)], [NEW], [(20.0, 6.0)]], [3, 5, 3])
        self.assertTeams(
            teams,
            [[(29.215338, 3.974674)], [(28.596067, 8.101789)], [(19.900690, 5.889720)]],
        )

    def test_three_teams_ranked_by_score(self):
        # #17: the scores rank the teams 1st, 3rd and 2nd
        teams, _ = rate([[NEW], [NEW], [NEW]], [10, 5, 7])
        self.assertTeams(
            teams,
            [[(27.869049, 8.205243)], [(21.413689, 8.058224)], [(25.717262, 8.058224)]],
        )

    def test_lower_score_wins(self):
        # Team 1's 68 wins, so the result is the 11-7 one, mirrored
        teams, _ = rate([[NEW], [NEW]], [72, 68], lower_score_wins=True)
        self.assertTeams(teams, [[(22.364611, 8.065901)], [(27.635389, 8.065901)]])

    def test_lower_score_wins_with_three_teams(self):
        lower, _ = rate([[NEW], [NEW], [NEW]], [-10, -5, -7], lower_score_wins=True)
        higher, _ = rate([[NEW], [NEW], [NEW]], [10, 5, 7])
        self.assertEqual(lower, higher)

    def test_uneven_teams_with_a_handicap(self):
        # The single player wins against two; the handicap plays for them
        teams, handicaps = rate([[NEW], [NEW, NEW]], [6, 3], handicaps={1: NEW_HANDICAP})
        self.assertTeams(teams, [[(28.160235, 8.236054)], [(21.839765, 8.236054)] * 2])
        self.assertSkills([handicaps[1]], [(3.160235, 8.236054)])

    def test_handicap_follows_the_team_size(self):
        # The same match with the teams the other way round
        teams, handicaps = rate([[NEW, NEW], [NEW]], [3, 6], handicaps={1: NEW_HANDICAP})
        self.assertTeams(teams, [[(21.839765, 8.236054)] * 2, [(28.160235, 8.236054)]])
        self.assertSkills([handicaps[1]], [(3.160235, 8.236054)])

    def test_learned_handicap(self):
        # A handicap that makes a single player as strong as two new players
        teams, handicaps = rate([[NEW], [NEW, NEW]], [6, 3], handicaps={1: (25.0, 2.0)})
        mu_single = teams[0][0][0]
        self.assertGreater(mu_single, DEFAULT_MU)
        # An even match, so winning it gains less than against the odds
        self.assertLess(mu_single, 28.160235)
        self.assertGreater(handicaps[1][0], 25.0)

    def test_handicap_for_several_teams(self):
        # In "1,1,2" the handicap plays for both single players. Its change is
        # the sum of its two copies' changes.
        _, handicaps = rate([[NEW], [NEW], [NEW, NEW]], [1, 1, 0], handicaps={1: NEW_HANDICAP})
        rated = MODEL.rate(
            [
                [MODEL.rating(*NEW), MODEL.rating(*NEW_HANDICAP)],
                [MODEL.rating(*NEW), MODEL.rating(*NEW_HANDICAP)],
                [MODEL.rating(*NEW), MODEL.rating(*NEW)],
            ],
            scores=[1, 1, 0],
        )
        copies = [(rated[i][1].mu, rated[i][1].sigma) for i in (0, 1)]
        self.assertAlmostEqual(
            handicaps[1][0], HANDICAP_MU + sum(mu - HANDICAP_MU for mu, _ in copies)
        )
        # Both copies lost some uncertainty, so the handicap loses more than either
        self.assertLess(handicaps[1][1], min(sigma for _, sigma in copies))
        self.assertSkills([handicaps[1]], [(1.967496, 8.228279)])

    def test_learned_handicap_for_several_teams(self):
        # The copies' changes add to what the handicap has already learned.
        # Starting from a mu of 0, as above, can't show that.
        _, handicaps = rate([[NEW], [NEW], [NEW, NEW]], [6, 3, 1], handicaps={1: (3.0, 4.0)})
        self.assertSkills([handicaps[1]], [(4.156518, 3.979586)])

    def test_combined_handicap_keeps_some_uncertainty(self):
        # Real matches stay far from this: even with hundreds of teams, a
        # handicap keeps most of its variance. But if the copies' shares ever
        # added up to more than all of it, the floor keeps the sigma real.
        sigma = 5.0
        _, new_sigma = _combine_copies((HANDICAP_MU, sigma), [(HANDICAP_MU, 0.1)] * 2)
        self.assertAlmostEqual(new_sigma, sqrt((sigma**2 + MODEL.tau**2) * MODEL.kappa))

    def test_unused_handicap(self):
        _, handicaps = rate([[NEW], [NEW]], [1, 0], handicaps={2: (3.0, 4.0)})
        self.assertEqual(handicaps, {2: (3.0, 4.0)})


class HandicapSizeTests(SimpleTestCase):
    def test_format_key(self):
        self.assertEqual(format_key([2, 1]), [1, 2])
        self.assertEqual(format_key([1, 2]), [1, 2])
        self.assertEqual(format_key((3, 1, 2)), [1, 2, 3])

    def test_handicapped_sizes(self):
        self.assertEqual(handicapped_sizes([1, 1]), [])
        self.assertEqual(handicapped_sizes([2, 2]), [])
        self.assertEqual(handicapped_sizes([1, 1, 1]), [])
        self.assertEqual(handicapped_sizes([1, 2]), [1])
        self.assertEqual(handicapped_sizes([2, 1]), [1])
        self.assertEqual(handicapped_sizes([1, 1, 2]), [1])
        self.assertEqual(handicapped_sizes([3, 1, 2]), [1, 2])


class FairnessTests(SimpleTestCase):
    def test_new_against_new_is_fair(self):
        # However uncertain their ratings, nobody is favoured
        self.assertAlmostEqual(fairness([[NEW], [NEW]]), 1.0)
        self.assertAlmostEqual(fairness([[NEW, NEW], [NEW, NEW]]), 1.0)
        self.assertAlmostEqual(fairness([[NEW], [NEW], [NEW]]), 1.0)

    def test_equal_settled_players(self):
        self.assertAlmostEqual(fairness([[(30.0, 2.0)], [(30.0, 2.0)]]), 1.0)

    def test_two_teams(self):
        # 1 - |p0 - p1|, from the chance that each team wins
        teams = [[(30.0, 2.0)], [(25.0, 2.0)]]
        p0, p1 = MODEL.predict_win([[MODEL.rating(*s) for s in team] for team in teams])
        self.assertGreater(p0, p1)
        self.assertAlmostEqual(fairness(teams), 1 - abs(p0 - p1))
        self.assertAlmostEqual(fairness(teams), 0.444291, places=6)

    def test_three_teams(self):
        value = fairness([[(35.0, 2.0)], [(25.0, 2.0)], [(25.0, 2.0)]])
        self.assertGreater(value, 0)
        self.assertLess(value, 1)

    def test_lopsided(self):
        self.assertLess(fairness([[(50.0, 1.0)], [(10.0, 1.0)]]), 0.001)

    def test_uneven_teams(self):
        # Without a learned handicap, one new player wins against two 7.9% of
        # the time
        self.assertAlmostEqual(fairness([[NEW], [NEW, NEW]], {1: NEW_HANDICAP}), 0.157299, places=6)
        # A handicap worth a whole player evens it out
        self.assertAlmostEqual(fairness([[NEW], [NEW, NEW]], {1: (25.0, 0.5)}), 1.0, places=2)

    def test_required_wait(self):
        self.assertEqual(required_wait(1.0), timedelta(0))
        self.assertEqual(required_wait(0.0), MAX_WAIT_TIME)
        self.assertEqual(required_wait(0.5), MAX_WAIT_TIME / 4)
        self.assertEqual(MAX_WAIT_TIME, timedelta(minutes=1))


class SplitTests(SimpleTestCase):
    def groupings(self, players, team_sizes):
        result = list(splits(players, team_sizes))
        for teams in result:
            self.assertEqual([len(team) for team in teams], list(team_sizes))
            self.assertEqual(sorted(p for team in teams for p in team), sorted(players))
        return result

    def test_two_against_two(self):
        self.assertEqual(
            self.groupings("abcd", [2, 2]),
            [[["a", "b"], ["c", "d"]], [["a", "c"], ["b", "d"]], [["a", "d"], ["b", "c"]]],
        )

    def test_one_against_two(self):
        self.assertEqual(
            self.groupings("abc", [1, 2]),
            [[["a"], ["b", "c"]], [["b"], ["a", "c"]], [["c"], ["a", "b"]]],
        )
        self.assertEqual(
            self.groupings("abc", [2, 1]),
            [[["a", "b"], ["c"]], [["a", "c"], ["b"]], [["b", "c"], ["a"]]],
        )

    def test_free_for_all(self):
        self.assertEqual(self.groupings("abc", [1, 1, 1]), [[["a"], ["b"], ["c"]]])

    def test_each_grouping_once(self):
        for team_sizes in ([3, 3], [2, 1, 2], [1, 2, 3], [2, 2, 2], [1, 1, 2]):
            with self.subTest(team_sizes=team_sizes):
                players = list(range(sum(team_sizes)))
                result = self.groupings(players, team_sizes)
                # Unordered groupings: n! / (product of size! * product of
                # the number of teams of each size!)
                count = factorial(len(players)) // (
                    prod(factorial(size) for size in team_sizes)
                    * prod(factorial(team_sizes.count(size)) for size in set(team_sizes))
                )
                self.assertEqual(len(result), count)
                groupings = {
                    frozenset((len(team), frozenset(team)) for team in teams) for teams in result
                }
                self.assertEqual(len(groupings), count)


class FindMatchTests(SimpleTestCase):
    def player(self, name, mu=DEFAULT_MU, sigma=DEFAULT_SIGMA, waited=timedelta(minutes=5)):
        return Player(user=name, skill=(mu, sigma), queued_at=NOW - waited)

    def find(self, players, team_sizes=(1, 1), handicaps=None):
        teams = find_match(players, list(team_sizes), handicaps or {}, NOW)
        return None if teams is None else [[player.user for player in team] for team in teams]

    def test_not_enough_players(self):
        self.assertIsNone(self.find([self.player("alice")]))
        self.assertIsNone(self.find([self.player(name) for name in "abc"], (2, 2)))

    def test_new_players_play_at_once(self):
        players = [self.player(name, waited=timedelta(0)) for name in ("alice", "bob")]
        self.assertEqual(self.find(players), [["alice"], ["bob"]])

    def test_players_close_in_skill(self):
        players = [
            self.player("weak", 10.0, 2.0),
            self.player("bob", 21.0, 2.0),
            self.player("strong", 30.0, 2.0),
            self.player("alice", 20.0, 2.0),
        ]
        self.assertEqual(self.find(players), [["alice"], ["bob"]])

    def test_longest_waits_first(self):
        players = [
            self.player("carol", waited=timedelta(seconds=5)),
            self.player("alice", waited=timedelta(seconds=30)),
            self.player("bob", waited=timedelta(seconds=10)),
        ]
        self.assertEqual(self.find(players), [["alice"], ["bob"]])

    def test_best_split(self):
        players = [
            self.player(name, mu, 2.0)
            for name, mu in [("a", 20.0), ("b", 22.0), ("c", 28.0), ("d", 30.0)]
        ]
        self.assertEqual(self.find(players, (2, 2)), [["a", "d"], ["b", "c"]])

    def test_strongest_player_alone(self):
        players = [
            self.player(name, mu, 2.0) for name, mu in [("a", 20.0), ("b", 25.0), ("c", 30.0)]
        ]
        self.assertEqual(self.find(players, (1, 2), {1: NEW_HANDICAP}), [["c"], ["a", "b"]])
        self.assertEqual(self.find(players, (2, 1), {1: NEW_HANDICAP}), [["a", "b"], ["c"]])

    def test_unfair_match_waits(self):
        alice = (35.0, 2.0)
        bob = (25.0, 2.0)
        wait = required_wait(fairness([[alice], [bob]]))
        self.assertGreater(wait, timedelta(seconds=30))
        self.assertLess(wait, MAX_WAIT_TIME)
        for waited, found in [(wait - timedelta(seconds=1), False), (wait, True)]:
            with self.subTest(waited=waited):
                players = [
                    self.player("alice", *alice, waited=waited),
                    self.player("bob", *bob, waited=MAX_WAIT_TIME),
                ]
                self.assertEqual(self.find(players) is not None, found)

    def test_fairest_match_that_has_waited(self):
        # Carol and Dave would make the fairest match, but it isn't perfectly
        # fair and they have just arrived
        players = [
            self.player("alice", 20.0, 2.0),
            self.player("bob", 24.0, 2.0),
            self.player("carol", 30.0, 2.0, waited=timedelta(0)),
            self.player("dave", 31.0, 2.0, waited=timedelta(0)),
        ]
        self.assertGreater(required_wait(fairness([[(30.0, 2.0)], [(31.0, 2.0)]])), timedelta(0))
        self.assertEqual(self.find(players), [["alice"], ["bob"]])
        players[2].queued_at = players[3].queued_at = NOW - timedelta(seconds=5)
        self.assertEqual(self.find(players), [["carol"], ["dave"]])

    def test_equally_fair_splits_keep_the_longest_waits_together(self):
        # Every split of new players is perfectly fair, so the first one stands
        players = [
            self.player(name, waited=timedelta(seconds=waited))
            for name, waited in [("c", 20), ("a", 40), ("d", 10), ("b", 30)]
        ]
        self.assertEqual(self.find(players, (2, 2)), [["a", "b"], ["c", "d"]])

    def test_every_player_has_to_wait(self):
        # One late arrival holds up the match, whichever team they would join
        skills = [("a", 20.0), ("b", 21.0), ("c", 23.0), ("d", 26.0)]
        _, value = best_split([self.player(*skill, 2.0) for skill in skills], [2, 2], {})
        wait = required_wait(value)
        self.assertGreater(wait, timedelta(0))

        def players(late=None):
            return [
                self.player(name, mu, 2.0, waited=timedelta(0) if name == late else wait)
                for name, mu in skills
            ]

        self.assertEqual(self.find(players(), (2, 2)), [["a", "d"], ["b", "c"]])
        for late, _ in skills:
            with self.subTest(late=late):
                self.assertIsNone(self.find(players(late), (2, 2)))

    def test_learned_handicap_starts_at_once(self):
        players = [self.player(name, waited=timedelta(0)) for name in "abc"]
        self.assertIsNone(self.find(players, (1, 2), {1: NEW_HANDICAP}))
        self.assertIsNotNone(self.find(players, (1, 2), {1: (25.0, 0.1)}))


class TickTestCase(TestCase):
    def queue_up(self, queue, *users):
        for user in users:
            Rating.objects.get_or_create(
                user=user, game=queue.game, defaults={"mu": DEFAULT_MU, "sigma": DEFAULT_SIGMA}
            )
            Ticket.objects.create(user=user, queue=queue)


class TickTests(TickTestCase):
    def test_new_players_match_at_once(self):
        queue = make_queue()
        alice, bob = make_user("alice"), make_user("bob")
        self.queue_up(queue, alice, bob)

        [match] = tick()

        self.assertEqual(match.queue, queue)
        self.assertEqual(
            {(score.user, score.team) for score in Score.objects.filter(match=match)},
            {(alice, 0), (bob, 1)},
        )
        self.assertFalse(Ticket.objects.exists())

    def test_waits_for_a_fairer_match(self):
        queue = make_queue()
        alice, bob = make_user("alice"), make_user("bob")
        self.queue_up(queue, alice, bob)
        Rating.objects.filter(user=alice).update(mu=40.0, sigma=2.0)

        self.assertEqual(tick(), [])
        self.assertEqual(Ticket.objects.count(), 2)

    def test_uses_the_learned_handicap(self):
        queue = make_queue("Tennis", "One against two", [2, 1])
        players = [make_user(name) for name in ("alice", "bob", "carol")]
        self.queue_up(queue, *players)
        self.assertEqual(tick(), [])

        FormatHandicap.objects.create(
            game=queue.game, team_sizes=[1, 2], team_size=1, mu=25.0, sigma=0.1
        )
        [match] = tick()
        self.assertEqual(
            sorted(Score.objects.filter(match=match).values_list("team", flat=True)), [0, 0, 1]
        )

    def test_ratings_of_other_games_dont_count(self):
        queue = make_queue()
        alice, bob = make_user("alice"), make_user("bob")
        self.queue_up(queue, alice, bob)
        chess = Game.objects.create(game_name="Chess")
        Rating.objects.create(user=alice, game=chess, mu=40.0, sigma=2.0)

        [match] = tick()

        self.assertEqual(match.queue, queue)

    def test_player_without_a_rating_counts_as_new(self):
        # Joining through the API creates one, but a ticket added in the admin
        # or the shell has none
        queue = make_queue()
        alice, bob = make_user("alice"), make_user("bob")
        self.queue_up(queue, alice)
        Ticket.objects.create(user=bob, queue=queue)

        [match] = tick()

        self.assertEqual({score.user for score in Score.objects.filter(match=match)}, {alice, bob})

    def test_handicaps_of_other_games_and_formats_dont_count(self):
        # Only a learned handicap would make this match fair at once (see
        # test_uses_the_learned_handicap)
        queue = make_queue("Tennis", "One against two", [1, 2])
        self.queue_up(queue, *[make_user(name) for name in ("alice", "bob", "carol")])
        chess = Game.objects.create(game_name="Chess")
        learned = {"team_size": 1, "mu": 25.0, "sigma": 0.1}
        FormatHandicap.objects.create(game=chess, team_sizes=[1, 2], **learned)
        FormatHandicap.objects.create(game=queue.game, team_sizes=[1, 3], **learned)

        self.assertEqual(tick(), [])

    def test_one_match_per_queue_per_tick(self):
        # Players for two matches: the second starts on the next tick, and
        # nobody is in both
        queue = make_queue()
        players = [make_user(name) for name in ("alice", "bob", "carol", "dave")]
        self.queue_up(queue, *players)

        [first] = tick()

        self.assertEqual(Score.objects.filter(match=first).count(), 2)
        self.assertEqual(Ticket.objects.count(), 2)

        [second] = tick()

        self.assertEqual(Score.objects.filter(match=second).count(), 2)
        self.assertEqual(set(Score.objects.values_list("user", flat=True)), {p.pk for p in players})
        self.assertFalse(Ticket.objects.exists())

    def test_teams_are_named_after_their_first_player(self):
        # By first name, or else by username, on every row of the team
        alice, bob, carol, dave = (make_user(name) for name in ("alice", "bob", "carol", "dave"))
        alice.first_name, bob.first_name = "Alice", "  "
        match = Match.objects.create(queue=make_queue("Tennis", "Doubles", [2, 2]), timestamp=NOW)

        create_scores(
            match,
            [[Player(user, NEW, NOW) for user in team] for team in [(alice, carol), (bob, dave)]],
        )

        self.assertEqual(
            set(Score.objects.filter(match=match).values_list("user", "team", "team_name")),
            {
                (alice.pk, 0, "Team of Alice"),
                (carol.pk, 0, "Team of Alice"),
                (bob.pk, 1, "Team of bob"),
                (dave.pk, 1, "Team of bob"),
            },
        )

    def test_match_query_budget(self):
        # Starting a match runs the same queries however many players it has:
        # after listing the queues, a savepoint (the transaction, outside
        # tests), the active tickets with their users, the players' ratings,
        # and in a nested savepoint, deleting the tickets and creating the
        # match and its scores. An uneven format also reads its handicaps.
        game = Game.objects.create(game_name="Tennis")
        # Learned, so that a 1v2 of new players is fair at once
        FormatHandicap.objects.create(game=game, team_sizes=[1, 2], team_size=1, mu=25.0, sigma=0.1)
        for match_format, queries in [([1, 1], 9), ([4, 4], 9), ([1, 1, 1, 1], 9), ([1, 2], 10)]:
            with self.subTest(match_format=match_format):
                queue = make_queue(game.game_name, "Test", match_format)
                players = [make_user(f"{queue.pk}-{i}") for i in range(sum(match_format))]
                self.queue_up(queue, *players)

                with self.assertNumQueries(1 + queries):
                    [match] = tick()

                self.assertEqual(Score.objects.filter(match=match).count(), len(players))
                self.assertFalse(Ticket.objects.exists())
            # Outside the subtest, so it runs even if the subtest failed
            queue.delete()

    def test_waiting_query_budget(self):
        # Too few players: a savepoint and the tickets
        queue = make_queue()
        alice = make_user("alice")
        self.queue_up(queue, alice)
        with self.assertNumQueries(1 + 3):
            self.assertEqual(tick(), [])

        # No fair match yet: the ratings too, however many players wait
        players = [make_user(name) for name in ("bob", "carol", "dave")]
        self.queue_up(queue, *players)
        for mu, player in zip([10.0, 25.0, 40.0, 55.0], [alice, *players], strict=True):
            Rating.objects.filter(user=player).update(mu=mu, sigma=1.0)
        with self.assertNumQueries(1 + 4):
            self.assertEqual(tick(), [])
        self.assertEqual(Ticket.objects.count(), 4)

    def test_query_budget_per_queue(self):
        # One query lists the queues with their games, and each queue then
        # costs what it does alone, whatever the others hold: 9 to start a
        # match (see test_match_query_budget), and 3 with too few players
        ready = [make_queue(f"Game {i}") for i in range(3)]
        for queue in ready:
            self.queue_up(queue, make_user(f"{queue.pk}-a"), make_user(f"{queue.pk}-b"))
        waiting = [make_queue("Chess", f"Queue {i}") for i in range(2)]

        with self.assertNumQueries(1 + len(ready) * 9 + len(waiting) * 3):
            matches = tick()

        self.assertEqual([match.queue for match in matches], ready)

    def test_reads_queues_and_tickets_in_a_fixed_order(self):
        # The order decides who plays when several choices are as good, so it
        # can't be left to the database. SQLite returns these rows by key
        # whatever the query says, so only the SQL can show this.
        self.queue_up(make_queue(), make_user("alice"), make_user("bob"))

        with CaptureQueriesContext(connection) as queries:
            tick()

        sql = "\n".join(query["sql"] for query in queries)
        self.assertIn('ORDER BY "matchmaking_queue"."queue_id" ASC', sql)
        self.assertIn('ORDER BY "matchmaking_ticket"."user_id" ASC', sql)

    def test_stale_tickets_arent_matched(self):
        queue = make_queue()
        alice, bob, carol = make_user("alice"), make_user("bob"), make_user("carol")
        self.queue_up(queue, alice, bob, carol)
        Ticket.objects.filter(user=alice).update(
            upd_timestamp=timezone.now() - KEEP_ALIVE_TIME - timedelta(seconds=1)
        )

        [match] = tick()

        self.assertEqual({score.user for score in Score.objects.filter(match=match)}, {bob, carol})
        self.assertEqual(list(Ticket.objects.values_list("user", flat=True)), [alice.pk])

    def interrupt(self, change):
        """
        Run `change` whenever `tick()` has read a queue's tickets, before it
        starts a match: a request racing the matchmaker.
        """

        def change_then_find_match(*args):
            change()
            return find_match(*args)

        return mock.patch.object(matchmaker, "find_match", side_effect=change_then_find_match)

    def assertNothingStarted(self):
        self.assertFalse(Match.objects.exists())
        self.assertFalse(Score.objects.exists())

    def test_cancelled_ticket_isnt_matched(self):
        queue = make_queue()
        alice, bob = make_user("alice"), make_user("bob")
        self.queue_up(queue, alice, bob)

        with self.interrupt(lambda: Ticket.objects.filter(user=alice).delete()):
            self.assertEqual(tick(), [])

        self.assertNothingStarted()
        self.assertEqual(list(Ticket.objects.values_list("user", flat=True)), [bob.pk])

    def test_ticket_moved_to_another_queue_isnt_matched(self):
        singles = make_queue()
        doubles = make_queue("Tennis", "Doubles", [2, 2])
        alice, bob = make_user("alice"), make_user("bob")
        self.queue_up(singles, alice, bob)
        bob_queued_at = Ticket.objects.get(user=bob).timestamp
        moved_at = timezone.now()

        # What joining another queue does to a ticket
        with self.interrupt(
            lambda: Ticket.objects.filter(user=alice).update(
                queue=doubles, timestamp=moved_at, upd_timestamp=moved_at
            )
        ):
            self.assertEqual(tick(), [])

        self.assertNothingStarted()
        self.assertEqual(
            set(Ticket.objects.values_list("user", "queue", "timestamp")),
            {(alice.pk, doubles.pk, moved_at), (bob.pk, singles.pk, bob_queued_at)},
        )

    def test_ticket_moved_with_the_same_joined_at_time_isnt_matched(self):
        singles = make_queue()
        doubles = make_queue("Tennis", "Doubles", [2, 2])
        alice, bob = make_user("alice"), make_user("bob")
        self.queue_up(singles, alice, bob)

        with self.interrupt(lambda: Ticket.objects.filter(user=alice).update(queue=doubles)):
            self.assertEqual(tick(), [])

        self.assertNothingStarted()
        self.assertEqual(
            set(Ticket.objects.values_list("user", "queue")),
            {(alice.pk, doubles.pk), (bob.pk, singles.pk)},
        )

    def test_ticket_that_rejoined_waits_for_the_next_tick(self):
        queue = make_queue()
        alice, bob = make_user("alice"), make_user("bob")
        self.queue_up(queue, alice, bob)
        rejoined_at = timezone.now()

        # Leaving and joining the same queue again restarts the wait
        with self.interrupt(
            lambda: Ticket.objects.filter(user=alice).update(
                timestamp=rejoined_at, upd_timestamp=rejoined_at
            )
        ):
            self.assertEqual(tick(), [])

        self.assertNothingStarted()
        self.assertEqual(Ticket.objects.get(user=alice).timestamp, rejoined_at)
        self.assertEqual(Ticket.objects.count(), 2)

        [match] = tick()
        self.assertEqual({score.user for score in Score.objects.filter(match=match)}, {alice, bob})
        self.assertFalse(Ticket.objects.exists())

    def test_other_tickets_can_change(self):
        queue = make_queue()
        alice, bob, carol = make_user("alice"), make_user("bob"), make_user("carol")
        self.queue_up(queue, alice, bob, carol)
        Rating.objects.filter(user=carol).update(mu=40.0)

        with self.interrupt(lambda: Ticket.objects.filter(user=carol).delete()):
            [match] = tick()

        self.assertEqual({score.user for score in Score.objects.filter(match=match)}, {alice, bob})
        self.assertFalse(Ticket.objects.exists())

    def test_failed_match_changes_nothing(self):
        queue = make_queue()
        alice, bob = make_user("alice"), make_user("bob")
        self.queue_up(queue, alice, bob)

        # Fail after the tickets are deleted and the match is created
        with (
            mock.patch.object(
                matchmaker, "create_scores", side_effect=DatabaseError("database is locked")
            ),
            self.assertLogs("matchmaking.matchmaker", "ERROR") as logs,
        ):
            self.assertEqual(tick(), [])

        [record] = logs.records
        self.assertIsInstance(record.exc_info[1], DatabaseError)
        self.assertNothingStarted()
        self.assertEqual(Ticket.objects.count(), 2)

        [match] = tick()
        self.assertEqual({score.user for score in Score.objects.filter(match=match)}, {alice, bob})

    def test_failing_queue_doesnt_stop_the_others(self):
        # Created first, so the tick tries it first
        broken = make_queue("Tennis", "Doubles", "2v2")
        queue = make_queue()
        alice, bob, carol, dave = (make_user(name) for name in ("alice", "bob", "carol", "dave"))
        self.queue_up(broken, carol, dave)
        self.queue_up(queue, alice, bob)

        with self.assertLogs("matchmaking.matchmaker", "ERROR") as logs:
            [match] = tick()

        [record] = logs.records
        self.assertIsInstance(record.exc_info[1], ValidationError)
        self.assertEqual(match.queue, queue)
        self.assertEqual({score.user for score in Score.objects.filter(match=match)}, {alice, bob})
        self.assertEqual(set(Ticket.objects.values_list("user", flat=True)), {carol.pk, dave.pk})

    def test_invalid_format_isnt_matched(self):
        # Saved without validation, say from the shell. A queue with one team
        # would otherwise start a match without opponents.
        for i, match_format in enumerate([[2], [2, 0], [], "1,1", {"teams": [1, 1]}]):
            with self.subTest(match_format=match_format):
                queue = make_queue("Tennis", f"Broken {i}", [1, 1])
                Queue.objects.filter(pk=queue.pk).update(match_format=match_format)
                self.queue_up(queue, make_user(f"alice{i}"), make_user(f"bob{i}"))

                with self.assertLogs("matchmaking.matchmaker", "ERROR") as logs:
                    self.assertEqual(tick(), [])

                [record] = logs.records
                self.assertIsInstance(record.exc_info[1], ValidationError)
                self.assertNothingStarted()
            # Outside the subtest, so it runs even if the subtest failed
            queue.delete()


class WaitingTests(TickTestCase):
    """`tick()` as time passes. The clock stands still until a test moves it."""

    ALICE = (35.0, 2.0)
    BOB = (25.0, 2.0)

    def setUp(self):
        travel = time_machine.travel(NOW, tick=False)
        self.clock = travel.start()
        self.addCleanup(travel.stop)
        self.queue = make_queue()
        self.alice, self.bob = make_user("alice"), make_user("bob")

    def queue_up_with_skills(self, alice, bob):
        self.queue_up(self.queue, self.alice, self.bob)
        for user, (mu, sigma) in ((self.alice, alice), (self.bob, bob)):
            Rating.objects.filter(user=user).update(mu=mu, sigma=sigma)

    def heartbeat(self, *users):
        """What `POST /matchmaking/heartbeat` does to these players' tickets."""
        Ticket.objects.filter(user__in=users).update(upd_timestamp=timezone.now())

    def assertStillQueueing(self):
        self.assertEqual(tick(), [])
        self.assertEqual(Ticket.objects.count(), 2)

    def test_match_starts_at_the_time_of_the_tick_without_a_result(self):
        self.queue_up(self.queue, self.alice, self.bob)
        self.clock.shift(timedelta(seconds=5))

        [match] = tick()

        self.assertEqual(match.timestamp, NOW + timedelta(seconds=5))
        self.assertFalse(match.has_concluded)
        self.assertIsNone(match.concluded_at)
        self.assertEqual(
            list(
                Score.objects.filter(match=match)
                .order_by("team")
                .values_list("user", "score", "score_confirmed", "rating_after", "sigma_after")
            ),
            [(self.alice.pk, None, False, None, None), (self.bob.pk, None, False, None, None)],
        )

    def test_unfair_match_starts_after_the_required_wait(self):
        self.queue_up_with_skills(self.ALICE, self.BOB)
        # From the weaker player, as `find_match()` sorts them
        wait = required_wait(fairness([[self.BOB], [self.ALICE]]))
        self.assertGreater(wait, KEEP_ALIVE_TIME)

        self.clock.shift(KEEP_ALIVE_TIME)
        self.heartbeat(self.alice, self.bob)
        self.clock.shift(wait - KEEP_ALIVE_TIME - timedelta(microseconds=1))
        self.assertStillQueueing()

        self.clock.shift(timedelta(microseconds=1))
        [match] = tick()
        self.assertEqual(match.timestamp, NOW + wait)
        self.assertFalse(Ticket.objects.exists())

    def test_any_match_starts_after_the_longest_wait(self):
        self.queue_up_with_skills((60.0, 1.0), (10.0, 1.0))

        self.clock.shift(KEEP_ALIVE_TIME)
        self.heartbeat(self.alice, self.bob)
        self.clock.shift(MAX_WAIT_TIME - KEEP_ALIVE_TIME - timedelta(seconds=1))
        self.assertStillQueueing()

        self.clock.shift(timedelta(seconds=1))
        self.assertEqual(len(tick()), 1)

    def test_the_wait_counts_from_joining_not_from_the_last_heartbeat(self):
        self.queue_up_with_skills(self.ALICE, self.BOB)
        wait = required_wait(fairness([[self.BOB], [self.ALICE]]))

        self.clock.shift(wait - timedelta(seconds=1))
        self.heartbeat(self.alice, self.bob)
        self.clock.shift(timedelta(seconds=1))

        self.assertEqual(len(tick()), 1)

    def test_paused_search_doesnt_start_when_the_wait_is_over(self):
        self.queue_up_with_skills(self.ALICE, self.BOB)
        wait = required_wait(fairness([[self.BOB], [self.ALICE]]))

        # Only Bob keeps sending heartbeats
        self.clock.shift(KEEP_ALIVE_TIME)
        self.heartbeat(self.bob)
        self.clock.shift(wait - KEEP_ALIVE_TIME)

        self.assertStillQueueing()

    def test_ticket_is_active_for_the_whole_keep_alive_time(self):
        self.queue_up(self.queue, self.alice, self.bob)

        self.clock.shift(KEEP_ALIVE_TIME)

        self.assertEqual(len(tick()), 1)

    def test_ticket_pauses_just_after_the_keep_alive_time(self):
        self.queue_up(self.queue, self.alice, self.bob)

        self.clock.shift(KEEP_ALIVE_TIME + timedelta(microseconds=1))

        self.assertStillQueueing()

    def test_same_skill_and_wait_go_by_ticket(self):
        # They all joined at this moment, and the choice doesn't change between
        # ticks. Only a reversed order shows here: on SQLite, leaving the order
        # out changes nothing (see test_reads_queues_and_tickets_in_a_fixed_order).
        carol = make_user("carol")
        self.queue_up(self.queue, carol, self.bob, self.alice)

        [match] = tick()

        self.assertEqual(
            list(Score.objects.filter(match=match).order_by("team").values_list("user", flat=True)),
            [self.alice.pk, self.bob.pk],
        )


class ExpireTicketsTests(TestCase):
    def test_deletes_tickets_without_a_heartbeat_for_too_long(self):
        queue = make_queue()
        now = timezone.now()
        abandoned = make_user("alice")
        paused = make_user("bob")
        active = make_user("carol")
        for user, since_heartbeat in (
            (abandoned, TICKET_EXPIRY + timedelta(minutes=1)),
            (paused, TICKET_EXPIRY - timedelta(minutes=1)),
            (active, timedelta(0)),
        ):
            Ticket.objects.create(user=user, queue=queue, upd_timestamp=now - since_heartbeat)

        self.assertEqual(expire_tickets(), [abandoned.pk])

        self.assertEqual(set(Ticket.objects.values_list("user", flat=True)), {paused.pk, active.pk})

    @time_machine.travel(NOW, tick=False)
    def test_ticket_lasts_for_the_whole_expiry_time(self):
        queue = make_queue()
        at_the_limit, just_over, long_over = (
            make_user("alice"),
            make_user("bob"),
            make_user("carol"),
        )
        for user, since_heartbeat in (
            (at_the_limit, TICKET_EXPIRY),
            (just_over, TICKET_EXPIRY + timedelta(microseconds=1)),
            (long_over, TICKET_EXPIRY + timedelta(hours=1)),
        ):
            Ticket.objects.create(user=user, queue=queue, upd_timestamp=NOW - since_heartbeat)

        self.assertEqual(expire_tickets(), [just_over.pk, long_over.pk])

        self.assertEqual(list(Ticket.objects.values_list("user", flat=True)), [at_the_limit.pk])
        self.assertEqual(expire_tickets(), [])


class UpdateRatingsTests(TestCase):
    def stored(self, match):
        """Each player's (mu, sigma) after the match, by team, from their `Score`s."""
        scores = Score.objects.filter(match=match).order_by("team", "score_id")
        teams = {}
        for score in scores:
            rating = Rating.objects.get(user=score.user, game=match.queue.game)
            self.assertEqual((score.rating_after, score.sigma_after), (rating.mu, rating.sigma))
            teams.setdefault(score.team, []).append((score.rating_after, score.sigma_after))
        return list(teams.values())

    def assertStored(self, match, expected):
        for team, expected_team in zip(self.stored(match), expected, strict=True):
            for (mu, sigma), (expected_mu, expected_sigma) in zip(team, expected_team, strict=True):
                self.assertAlmostEqual(mu, expected_mu, places=6)
                self.assertAlmostEqual(sigma, expected_sigma, places=6)

    def test_one_against_one(self):
        alice, bob = make_user("alice"), make_user("bob")
        match = make_match(make_queue(), [[alice], [bob]], scores=[11, 7])
        update_ratings(match)
        self.assertStored(match, [[(27.635389, 8.065901)], [(22.364611, 8.065901)]])
        self.assertFalse(FormatHandicap.objects.exists())

    def test_three_teams(self):
        # #17
        players = [make_user(name) for name in ("alice", "bob", "carol")]
        queue = make_queue("TestGame", "Multiplayer", [1, 1, 1])
        match = make_match(queue, [[player] for player in players], scores=[10, 5, 7])
        update_ratings(match)
        self.assertStored(
            match,
            [[(27.869049, 8.205243)], [(21.413689, 8.058224)], [(25.717262, 8.058224)]],
        )

    def test_lower_score_wins(self):
        alice, bob = make_user("alice"), make_user("bob")
        queue = make_queue("Golf", "Singles", [1, 1])
        queue.game.lower_score_wins = True
        queue.game.save()
        match = make_match(queue, [[alice], [bob]], scores=[72, 68])
        update_ratings(Match.objects.get(pk=match.pk))
        self.assertStored(match, [[(22.364611, 8.065901)], [(27.635389, 8.065901)]])

    def test_creates_missing_ratings(self):
        alice, bob = make_user("alice"), make_user("bob")
        match = make_match(make_queue(), [[alice], [bob]], scores=[11, 7])
        Rating.objects.filter(user=bob).delete()
        update_ratings(match)
        self.assertStored(match, [[(27.635389, 8.065901)], [(22.364611, 8.065901)]])

    def test_changes_only_the_players_ratings_in_the_game(self):
        alice, bob, carol = make_user("alice"), make_user("bob"), make_user("carol")
        queue = make_queue()
        match = make_match(queue, [[alice], [bob]], scores=[11, 7])
        # Newer than the match's ratings, so that a query for a player's
        # ratings in any game would find these last
        chess = Game.objects.create(game_name="Chess")
        Rating.objects.create(user=alice, game=chess, mu=30.0, sigma=4.0)
        Rating.objects.create(user=carol, game=queue.game, mu=31.0, sigma=5.0)

        with mock.patch.object(
            Rating.objects, "bulk_update", wraps=Rating.objects.bulk_update
        ) as save:
            update_ratings(match)

        self.assertStored(match, [[(27.635389, 8.065901)], [(22.364611, 8.065901)]])
        for user, game, skill in ((alice, chess, (30.0, 4.0)), (carol, queue.game, (31.0, 5.0))):
            rating = Rating.objects.get(user=user, game=game)
            self.assertEqual((rating.mu, rating.sigma), skill)
        # Not even written back unchanged: the transaction has locked only the
        # players' rows, so saving another row could undo the update of a match
        # that concludes at the same time
        self.assertCountEqual(
            [rating.user_id for rating in save.call_args.args[0]], [alice.pk, bob.pk]
        )

    def test_teams_rows_can_be_mixed(self):
        # By `team`, not by the order the rows were written in
        alice, bob, carol, dave = (make_user(name) for name in ("alice", "bob", "carol", "dave"))
        match = Match.objects.create(queue=make_queue("Tennis", "Doubles", [2, 2]), timestamp=NOW)
        for user, team, score in [(alice, 0, 6), (carol, 1, 3), (bob, 0, 6), (dave, 1, 3)]:
            Score.objects.create(match=match, user=user, team=team, score=score)

        update_ratings(match)

        expected, _ = rate([[NEW, NEW], [NEW, NEW]], [6, 3])
        self.assertStored(match, expected)

    def test_first_row_of_a_team_counts(self):
        # Writers set a team's score on all of its rows, but if they ever
        # differ, the first one is the result that players see
        alice, bob, carol, dave = (make_user(name) for name in ("alice", "bob", "carol", "dave"))
        queue = make_queue("Tennis", "Doubles", [2, 2])
        match = make_match(queue, [[alice, bob], [carol, dave]], scores=[6, 3])
        Score.objects.filter(match=match, user=bob).update(score=0)

        with CaptureQueriesContext(connection) as queries:
            update_ratings(match)

        expected, _ = rate([[NEW, NEW], [NEW, NEW]], [6, 3])
        self.assertStored(match, expected)
        # SQLite returns a match's rows by key anyway, so only the SQL shows that
        # `score_id` decides which row is first
        self.assertIn(
            'ORDER BY "matchmaking_score"."team" ASC, "matchmaking_score"."score_id" ASC',
            "\n".join(query["sql"] for query in queries),
        )

    def test_query_budget(self):
        # However many players: the scores, the ratings, creating the missing
        # ones, then saving the scores and the ratings
        players = [make_user(name) for name in ("alice", "bob", "carol", "dave", "erin", "frank")]
        queue = make_queue("Tennis", "Triples", [3, 3])
        teams = [players[:3], players[3:]]
        match = make_match(queue, teams, scores=[6, 3])
        Rating.objects.filter(user__in=players[1:3]).delete()
        with self.assertNumQueries(5):
            update_ratings(match)
        self.assertEqual(Rating.objects.filter(game=queue.game).count(), 6)

        match = make_match(queue, teams, scores=[3, 6])
        with self.assertNumQueries(4):
            update_ratings(match)

    def test_handicap_query_budget(self):
        # An uneven format also locks its handicaps, one per smaller team size,
        # and saves them. Its first match creates them and then locks them.
        players = [make_user(name) for name in ("alice", "bob", "carol", "dave", "erin", "frank")]
        queue = make_queue("TestGame", "1v2v3", [1, 2, 3])
        teams = [players[:1], players[1:3], players[3:]]
        match = make_match(queue, teams, scores=[6, 3, 1])
        with self.assertNumQueries(4 + 4):
            update_ratings(match)
        self.assertEqual(
            sorted(FormatHandicap.objects.values_list("team_sizes", "team_size")),
            [([1, 2, 3], 1), ([1, 2, 3], 2)],
        )

        match = make_match(queue, teams, scores=[6, 3, 1])
        with self.assertNumQueries(4 + 2):
            update_ratings(match)
        self.assertEqual(FormatHandicap.objects.count(), 2)

    def test_handicaps_lock_in_one_order(self):
        # Like the ratings: two matches of a format lock the same rows, and
        # must not take them in different orders
        game = make_queue().game
        with CaptureQueriesContext(connection) as queries:
            lock_handicaps(game, [1, 2, 3])
        selects = [query["sql"] for query in queries if query["sql"].startswith("SELECT")]
        self.assertEqual(len(selects), 2)  # Before and after creating them
        table = FormatHandicap._meta.db_table
        for select in selects:
            self.assertIn(f'ORDER BY "{table}"."team_size" ASC', select)

    def test_handicap_created_by_another_match_at_the_same_time(self):
        # Two first matches of a format both find no handicap. The one that
        # loses the race uses the winner's, so that no rating is lost.
        game = make_queue().game
        create_handicaps = FormatHandicap.objects.bulk_create

        def create_after_the_other_match(handicaps, **kwargs):
            FormatHandicap.objects.create(
                game=game, team_sizes=[1, 2], team_size=1, mu=3.0, sigma=7.0
            )
            return create_handicaps(handicaps, **kwargs)

        with mock.patch.object(
            FormatHandicap.objects, "bulk_create", side_effect=create_after_the_other_match
        ):
            locked = lock_handicaps(game, [1, 2])

        self.assertEqual((locked[1].mu, locked[1].sigma), (3.0, 7.0))
        self.assertEqual(FormatHandicap.objects.count(), 1)

    def test_handicap_of_the_largest_team_is_ignored(self):
        # Only the smaller teams play with a handicap, whatever is stored
        alice, bob, carol = make_user("alice"), make_user("bob"), make_user("carol")
        queue = make_queue("TestGame", "1v2", [1, 2])
        FormatHandicap.objects.create(
            game=queue.game, team_sizes=[1, 2], team_size=2, mu=50.0, sigma=1.0
        )
        match = make_match(queue, [[alice], [bob, carol]], scores=[6, 3])

        update_ratings(match)

        self.assertEqual(FormatHandicap.objects.get(team_size=2).mu, 50.0)
        expected, _ = rate(
            [[NEW], [NEW, NEW]], [6, 3], handicaps={1: (HANDICAP_MU, HANDICAP_SIGMA)}
        )
        self.assertStored(match, expected)

    def test_unreported_score(self):
        alice, bob = make_user("alice"), make_user("bob")
        queue = make_queue()
        for scores in (None, [11, None], [None, 7]):
            with self.subTest(scores=scores):
                match = make_match(queue, [[alice], [bob]], scores=scores)
                with self.assertRaises(ValueError):
                    update_ratings(match)
                self.assertFalse(Score.objects.exclude(rating_after=None).exists())

    def test_uneven_teams(self):
        dave, alice, bob = make_user("dave"), make_user("alice"), make_user("bob")
        queue = make_queue("TestGame", "1v2", [1, 2])
        match = make_match(queue, [[dave], [alice, bob]], scores=[6, 3])
        update_ratings(match)
        self.assertStored(match, [[(28.160235, 8.236054)], [(21.839765, 8.236054)] * 2])

        handicap = FormatHandicap.objects.get()
        self.assertEqual(
            (handicap.game, handicap.team_sizes, handicap.team_size), (queue.game, [1, 2], 1)
        )
        self.assertAlmostEqual(handicap.mu, 3.160235, places=6)
        self.assertAlmostEqual(handicap.sigma, 8.236054, places=6)

    def test_handicap_carries_over(self):
        # The second match starts from the handicap that the first one left,
        # in either team order, but another format or game has its own
        users = [make_user(name) for name in ("alice", "bob", "carol")]
        one_two = make_queue("TestGame", "1v2", [1, 2])
        two_one = make_queue("TestGame", "2v1", [2, 1])
        update_ratings(make_match(one_two, [users[:1], users[1:]], scores=[6, 3]))
        after_one = FormatHandicap.objects.get()
        update_ratings(make_match(two_one, [users[1:], users[:1]], scores=[3, 6]))
        after_two = FormatHandicap.objects.get()
        self.assertGreater(after_two.mu, after_one.mu)
        self.assertLess(after_two.sigma, after_one.sigma)

        other_game = make_queue("Tennis", "1v2", [1, 2])
        update_ratings(make_match(other_game, [users[:1], users[1:]], scores=[6, 3]))
        one_three = make_queue("TestGame", "1v3", [1, 3])
        dave = make_user("dave")
        update_ratings(make_match(one_three, [users[:1], [*users[1:], dave]], scores=[6, 3]))
        self.assertEqual(
            sorted(
                FormatHandicap.objects.values_list("game__game_name", "team_sizes", "team_size")
            ),
            [("Tennis", [1, 2], 1), ("TestGame", [1, 2], 1), ("TestGame", [1, 3], 1)],
        )


@skipUnless(connection.vendor == "postgresql", "PostgreSQL's row locks")
class ConcurrentHandicapTests(TransactionTestCase):
    """lock_handicaps() in two transactions at once, each on a connection of its own."""

    def test_two_first_matches_of_a_format(self):
        # Both find no handicaps. The second one's insert waits for the first
        # transaction, then skips the rows it committed and locks them
        game = Game.objects.create(game_name="Croquet")
        created, release = threading.Event(), threading.Event()
        results = {}

        def first():
            try:
                with transaction.atomic():
                    results["first"] = lock_handicaps(game, [1, 2, 3])
                    created.set()
                    release.wait(10)
            finally:
                connection.close()

        def second():
            created.wait(10)
            try:
                with transaction.atomic():
                    results["second"] = lock_handicaps(game, [1, 2, 3])
            except DatabaseError as error:
                results["second"] = error
            finally:
                connection.close()

        threads = [threading.Thread(target=first), threading.Thread(target=second)]
        for thread in threads:
            thread.start()
        try:
            self.assertTrue(created.wait(10))
            threads[1].join(0.5)
            self.assertTrue(threads[1].is_alive(), "The second didn't wait for the first")
        finally:
            release.set()
            for thread in threads:
                thread.join(10)

        ids = {size: handicap.pk for size, handicap in results["first"].items()}
        self.assertEqual(set(ids), {1, 2})
        self.assertIsInstance(results["second"], dict, results["second"])
        self.assertEqual({size: handicap.pk for size, handicap in results["second"].items()}, ids)
        self.assertEqual(FormatHandicap.objects.filter(game=game).count(), 2)
