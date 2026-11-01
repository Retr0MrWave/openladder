from datetime import UTC, datetime, timedelta
from io import StringIO

from django.core.management import CommandError, call_command
from django.test import TestCase

from matchmaking.api.testing import make_match, make_queue, make_user
from matchmaking.matchmaker import HANDICAP_MU, HANDICAP_SIGMA, rate
from matchmaking.models import FormatHandicap, Match, Rating, Score
from matchmaking.ratings import DEFAULT_MU, DEFAULT_SIGMA

NEW = (DEFAULT_MU, DEFAULT_SIGMA)
T0 = datetime(2026, 10, 1, 12, 0, tzinfo=UTC)


def at(minutes: float) -> datetime:
    return T0 + timedelta(minutes=minutes)


class RecomputeRatingsTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.singles = make_queue("Tennis", "Singles", [1, 1])
        cls.one_two = make_queue("Tennis", "1v2", [1, 2])
        cls.chess = make_queue("Chess", "Blitz", [1, 1])
        cls.alice, cls.bob = make_user("alice"), make_user("bob")
        cls.carol, cls.dave = make_user("carol"), make_user("dave")

    def concluded(self, queue, teams, scores, created, concluded=None, rating_changes=None):
        """
        A concluded match, every score confirmed, with made-up rating changes
        like the ones an older rating system stored.
        """
        players = [user for team in teams for user in team]
        return make_match(
            queue,
            teams,
            scores=scores,
            confirmed=players,
            concluded=True,
            created_at=at(created),
            concluded_at=at(concluded if concluded is not None else created),
            rating_changes=rating_changes
            or {user: (20.0 + i, 5.0 + i) for i, user in enumerate(players)},
        )

    def recompute(self, *args) -> str:
        out = StringIO()
        call_command("recompute_ratings", *args, stdout=out)
        return out.getvalue()

    def snapshot(self):
        """Every stored rating value."""
        return (
            list(Rating.objects.order_by("pk").values_list("pk", "mu", "sigma")),
            list(
                Score.objects.order_by("pk").values_list(
                    "pk", "rating_after", "rating_delta", "sigma_before", "sigma_after"
                )
            ),
            list(FormatHandicap.objects.order_by("pk").values_list("pk", "mu", "sigma")),
        )

    def skill(self, user, queue):
        rating = Rating.objects.get(user=user, game=queue.game)
        return rating.mu, rating.sigma

    def assertSkill(self, actual, expected):
        self.assertAlmostEqual(actual[0], expected[0], places=9)
        self.assertAlmostEqual(actual[1], expected[1], places=9)

    def test_replays_in_order_of_conclusion(self):
        # The second match was created first, but concluded last
        first = self.concluded(self.singles, [[self.alice], [self.bob]], [6, 3], created=5)
        second = self.concluded(
            self.singles, [[self.alice], [self.bob]], [2, 6], created=1, concluded=10
        )

        self.recompute()

        [[alice_1], [bob_1]], _ = rate([[NEW], [NEW]], [6, 3])
        [[alice_2], [bob_2]], _ = rate([[alice_1], [bob_1]], [2, 6])
        self.assertSkill(self.skill(self.alice, self.singles), alice_2)
        self.assertSkill(self.skill(self.bob, self.singles), bob_2)

        for match, user, before, after in [
            (first, self.alice, NEW, alice_1),
            (first, self.bob, NEW, bob_1),
            (second, self.alice, alice_1, alice_2),
            (second, self.bob, bob_1, bob_2),
        ]:
            with self.subTest(match=match.pk, user=user.username):
                score = Score.objects.get(match=match, user=user)
                self.assertAlmostEqual(score.rating_after, after[0])
                self.assertAlmostEqual(score.rating_delta, after[0] - before[0])
                self.assertAlmostEqual(score.sigma_before, before[1])
                self.assertAlmostEqual(score.sigma_after, after[1])

    def test_same_time_by_match_id(self):
        first = self.concluded(self.singles, [[self.alice], [self.bob]], [6, 3], created=1)
        second = self.concluded(self.singles, [[self.alice], [self.bob]], [6, 3], created=1)
        self.recompute()
        self.assertAlmostEqual(
            Score.objects.get(match=second, user=self.alice).sigma_before,
            Score.objects.get(match=first, user=self.alice).sigma_after,
        )

    def test_without_conclusion_time(self):
        # Concluded before the time was stored: it counts from its creation
        old = self.concluded(self.singles, [[self.alice], [self.bob]], [6, 3], created=5)
        Match.objects.filter(pk=old.pk).update(concluded_at=None)
        newer = self.concluded(
            self.singles, [[self.alice], [self.bob]], [6, 3], created=1, concluded=3
        )
        self.recompute()
        self.assertAlmostEqual(
            Score.objects.get(match=old, user=self.alice).sigma_before,
            Score.objects.get(match=newer, user=self.alice).sigma_after,
        )

    def test_fills_legacy_rows(self):
        match = self.concluded(self.singles, [[self.alice], [self.bob]], [6, 3], created=1)
        Score.objects.update(sigma_before=None, sigma_after=None)
        self.recompute()
        for score in Score.objects.filter(match=match):
            self.assertAlmostEqual(score.sigma_before, DEFAULT_SIGMA)
            self.assertLess(score.sigma_after, DEFAULT_SIGMA)

    def test_creates_missing_ratings(self):
        self.concluded(self.singles, [[self.alice], [self.bob]], [6, 3], created=1)
        Rating.objects.filter(user=self.bob).delete()
        output = self.recompute()
        [_, [bob]], _ = rate([[NEW], [NEW]], [6, 3])
        self.assertSkill(self.skill(self.bob, self.singles), bob)
        self.assertIn("bob: none -> ", output)

    def test_resets_ratings_without_matches(self):
        Rating.objects.create(user=self.carol, game=self.singles.game, mu=40.0, sigma=2.0)
        self.recompute()
        self.assertEqual(self.skill(self.carol, self.singles), NEW)

    def test_skips_matches_not_fully_confirmed(self):
        self.concluded(self.singles, [[self.alice], [self.bob]], [6, 3], created=1)
        unconfirmed = self.concluded(self.singles, [[self.alice], [self.bob]], [0, 6], created=2)
        Score.objects.filter(match=unconfirmed, user=self.bob).update(score_confirmed=False)
        unconcluded = make_match(
            self.singles, [[self.alice], [self.bob]], scores=[6, 3], created_at=at(3)
        )

        output = self.recompute()

        # Only the first match counts
        [[alice], [bob]], _ = rate([[NEW], [NEW]], [6, 3])
        self.assertSkill(self.skill(self.alice, self.singles), alice)
        self.assertSkill(self.skill(self.bob, self.singles), bob)
        for match in (unconfirmed, unconcluded):
            self.assertFalse(Score.objects.filter(match=match).exclude(rating_after=None).exists())
        self.assertIn("Tennis: replayed 1 match, skipped 1", output)

    def test_handicaps(self):
        FormatHandicap.objects.create(
            game=self.singles.game, team_sizes=[1, 2], team_size=1, mu=12.0, sigma=3.0
        )
        unused = FormatHandicap.objects.create(
            game=self.singles.game, team_sizes=[1, 3], team_size=1, mu=12.0, sigma=3.0
        )
        self.concluded(self.one_two, [[self.dave], [self.alice, self.bob]], [6, 3], created=1)

        self.recompute()

        handicap = FormatHandicap.objects.get(team_sizes=[1, 2])
        self.assertAlmostEqual(handicap.mu, 3.160235, places=6)
        self.assertAlmostEqual(handicap.sigma, 8.236054, places=6)
        unused.refresh_from_db()
        self.assertEqual((unused.mu, unused.sigma), (HANDICAP_MU, HANDICAP_SIGMA))

    def test_lower_score_wins(self):
        self.singles.game.lower_score_wins = True
        self.singles.game.save()
        self.concluded(self.singles, [[self.alice], [self.bob]], [72, 68], created=1)
        self.recompute()
        self.assertGreater(self.skill(self.bob, self.singles)[0], DEFAULT_MU)

    def test_idempotent(self):
        self.concluded(self.singles, [[self.alice], [self.bob]], [6, 3], created=1)
        self.concluded(self.one_two, [[self.carol], [self.alice, self.dave]], [6, 6], created=2)
        self.concluded(self.chess, [[self.bob], [self.carol]], [1, 0], created=3)

        self.recompute()
        once = self.snapshot()
        self.recompute()
        self.assertEqual(self.snapshot(), once)

    def test_dry_run(self):
        self.concluded(self.singles, [[self.alice], [self.bob]], [6, 3], created=1)
        self.concluded(self.one_two, [[self.carol], [self.alice, self.dave]], [6, 3], created=2)
        before = self.snapshot()

        output = self.recompute("--dry-run")

        self.assertEqual(self.snapshot(), before)
        self.assertFalse(FormatHandicap.objects.exists())
        self.assertIn("Tennis: replayed 2 matches", output)
        self.assertIn("Dry run: nothing was saved.", output)
        # It shows the changes
        self.assertIn("alice: 1572 -> ", output)

    def test_one_game(self):
        self.concluded(self.singles, [[self.alice], [self.bob]], [6, 3], created=1)
        self.concluded(self.chess, [[self.alice], [self.bob]], [6, 3], created=2)
        chess_before = (
            list(Rating.objects.filter(game=self.chess.game).values_list("mu", "sigma")),
            list(
                Score.objects.filter(match__queue=self.chess).values_list(
                    "rating_after", "rating_delta", "sigma_before", "sigma_after"
                )
            ),
        )

        output = self.recompute("--game", str(self.singles.game.pk))

        self.assertIn("Tennis", output)
        self.assertNotIn("Chess", output)
        self.assertEqual(
            (
                list(Rating.objects.filter(game=self.chess.game).values_list("mu", "sigma")),
                list(
                    Score.objects.filter(match__queue=self.chess).values_list(
                        "rating_after", "rating_delta", "sigma_before", "sigma_after"
                    )
                ),
            ),
            chess_before,
        )
        [[alice], _], _ = rate([[NEW], [NEW]], [6, 3])
        self.assertSkill(self.skill(self.alice, self.singles), alice)

    def test_unknown_game(self):
        with self.assertRaisesMessage(CommandError, "There is no game with ID 999."):
            self.recompute("--game", "999")
