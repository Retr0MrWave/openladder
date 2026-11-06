"""
Whole matches through the API, the way the SPA plays them. Every step is a
request to /api/v1, except `tick()`, which `manage.py run_matchmaker` runs. The
endpoints' details are tested per area; these tests check that they fit
together.
"""

from datetime import UTC, datetime, timedelta
from http import HTTPStatus

import time_machine
from django.test import TestCase

from matchmaking.api.testing import CsrfClient, csrf_client, make_queue, make_user
from matchmaking.matchmaker import KEEP_ALIVE_TIME, fairness, required_wait, tick
from matchmaking.models import Rating

NOW = datetime(2026, 11, 1, 12, 0, tzinfo=UTC)
PASSWORD = "Test-password-1"
NOT_SEARCHING = {"status": "not_searching", "ticket": None, "current_match_id": None}


def my_win(room: dict) -> dict:
    """A `ScoresIn` body in which the team of the player who fetched `room` wins 6-3."""
    return {
        "scores": [
            {
                "team_index": team["index"],
                "score": 6 if team["index"] == room["my_team_index"] else 3,
            }
            for team in room["teams"]
        ]
    }


def seen(room: dict) -> dict:
    """A `ScoresIn` body with the result in `room`, as confirming and rejecting send it back."""
    return {
        "scores": [{"team_index": team["index"], "score": team["score"]} for team in room["teams"]]
    }


class Player:
    """One person's browser session. Each request checks the response's status."""

    def __init__(self, test: TestCase, client: CsrfClient):
        self.test = test
        self.client = client

    def check(self, response, status: int):
        self.test.assertEqual(response.status_code, status, response.content)
        return response.json() if response.content else None

    def get(self, path: str, status: int = HTTPStatus.OK):
        return self.check(self.client.get(f"/api/v1{path}"), status)

    def post(self, path: str, body: dict | None = None, status: int = HTTPStatus.OK):
        response = self.client.post(f"/api/v1{path}", body, content_type="application/json")
        return self.check(response, status)

    def put(self, path: str, body: dict) -> dict:
        response = self.client.put(f"/api/v1{path}", body, content_type="application/json")
        return self.check(response, HTTPStatus.OK)

    def join(self, queue_id: int) -> dict:
        return self.put("/matchmaking/ticket", {"queue_id": queue_id})

    def heartbeat(self) -> dict:
        return self.post("/matchmaking/heartbeat")

    def status(self) -> dict:
        return self.get("/matchmaking/status")

    def report(self, match_id: int, scores: dict) -> dict:
        return self.post(f"/matches/{match_id}/scores", scores)

    def confirm(self, match_id: int) -> dict:
        """Confirm the result, as this player sees it now."""
        room = self.get(f"/matches/{match_id}")
        self.test.assertIs(room["needs_my_confirmation"], True)
        return self.post(f"/matches/{match_id}/scores/confirm", seen(room))

    def reject(self, match_id: int) -> dict:
        room = self.get(f"/matches/{match_id}")
        return self.post(f"/matches/{match_id}/scores/reject", seen(room))


class MatchFlowTests(TestCase):
    """The clock stands still until a test moves it."""

    @classmethod
    def setUpTestData(cls):
        cls.singles = make_queue("Tennis", "Singles", [1, 1])

    def setUp(self):
        travel = time_machine.travel(NOW, tick=False)
        self.clock = travel.start()
        self.addCleanup(travel.stop)

    def visitor(self) -> Player:
        """Someone who has opened the site: not logged in, with a CSRF token."""
        player = Player(self, CsrfClient())
        self.assertTrue(player.get("/auth/csrf")["csrf_token"])
        return player

    def logged_in(self, username: str) -> Player:
        return Player(self, csrf_client(make_user(username)))

    def play(self, winner: Player, loser: Player, match_id: int) -> dict:
        """Finish a 1v1: the winner reports, the loser confirms. Returns the concluded match."""
        winner.report(match_id, my_win(winner.get(f"/matches/{match_id}")))
        return loser.confirm(match_id)

    def test_one_against_one(self):
        make_user("bob", PASSWORD)
        alice, bob = self.visitor(), self.visitor()
        alice.post(
            "/auth/register", {"username": "alice", "password": PASSWORD}, HTTPStatus.CREATED
        )
        bob.post("/auth/login", {"username": "bob", "password": PASSWORD})

        # Neither has played: they have no rating and no match
        [game] = alice.get("/games")
        [queue] = game["queues"]
        self.assertIsNone(game["my_rating"])
        alice.get("/matches/current", HTTPStatus.NOT_FOUND)

        # They search, and the first tick matches them
        for player in (alice, bob):
            self.assertEqual(player.join(queue["id"])["status"], "searching")
            self.assertEqual(player.heartbeat()["status"], "searching")
        [match] = tick()
        for player in (alice, bob):
            self.assertEqual(
                player.heartbeat(),
                {"status": "match_found", "ticket": None, "current_match_id": match.pk},
            )

        # Both are in the match, on different teams
        room, bobs_room = alice.get("/matches/current"), bob.get("/matches/current")
        self.assertEqual(room["id"], match.pk)
        self.assertEqual(bobs_room["id"], match.pk)
        self.assertEqual(room["queue"]["id"], queue["id"])
        self.assertEqual(room["status"], "awaiting_scores")
        self.assertEqual({room["my_team_index"], bobs_room["my_team_index"]}, {0, 1})
        self.assertEqual(
            {team["name"]: team["score"] for team in room["teams"]},
            {"Team of alice": None, "Team of bob": None},
        )

        # Alice reports, which only needs Bob's confirmation now
        room = alice.report(match.pk, my_win(room))
        self.assertEqual(room["status"], "awaiting_confirmation")
        self.assertIs(room["needs_my_confirmation"], False)
        self.assertEqual(alice.get("/games")[0]["my_rating"], 1500)

        # Bob's confirmation concludes the match, with the score as the result
        room = bob.confirm(match.pk)
        self.assertEqual(room["status"], "concluded")
        self.assertEqual(
            {team["name"]: team["score"] for team in room["teams"]},
            {"Team of alice": 6, "Team of bob": 3},
        )

        # Everywhere a client looks, Alice went up from 1500 and Bob went down.
        # 1583 is 1500 + 24 * (27.635389 - 3 * 8.065901), from the rating tests.
        self.assertEqual(
            sorted(
                (player["user"]["username"], player["rating_after"], player["rating_delta"])
                for team in room["teams"]
                for player in team["players"]
            ),
            [("alice", 1583, 83), ("bob", 1456, -44)],
        )
        for player, rating, delta in ((alice, 1583, 83), (bob, 1456, -44)):
            [game] = player.get("/games")
            self.assertEqual(game["my_rating"], rating)
            self.assertIs(game["my_rating_provisional"], True)

            stats = player.get("/me/stats")
            self.assertEqual(stats["matches_played"], 1)
            self.assertEqual(stats["highest_rated_game"]["rating"], rating)

            [history] = player.get("/me/matches")["items"]
            self.assertEqual(
                (history["id"], history["status"], history["rating_after"]),
                (match.pk, "concluded", rating),
            )
            self.assertEqual(history["rating_delta"], delta)

            [point] = player.get(f"/me/games/{game['id']}/rating-history")["points"]
            self.assertEqual(
                (point["match_id"], point["rating"], point["rating_delta"]),
                (match.pk, rating, delta),
            )

            # And they are free to search again
            self.assertEqual(player.status(), NOT_SEARCHING)
            player.get("/matches/current", HTTPStatus.NOT_FOUND)

        leaderboard = alice.get(f"/games/{game['id']}/leaderboard")
        self.assertEqual(
            [(entry["user"]["username"], entry["rating"]) for entry in leaderboard["items"]],
            [("alice", 1583), ("bob", 1456)],
        )

    def test_two_against_two_with_a_rejected_result(self):
        doubles = make_queue("Tennis", "Doubles", [2, 2])
        players = [self.logged_in(name) for name in ("alice", "bob", "carol", "dave")]
        for player in players[:3]:
            player.join(doubles.pk)
        self.assertEqual(tick(), [])  # One player short
        players[3].join(doubles.pk)

        [match] = tick()

        rooms = {player: player.get("/matches/current") for player in players}
        [winner, teammate], [opponent, other_opponent] = (
            [player for player in players if rooms[player]["my_team_index"] == index]
            for index in (0, 1)
        )

        # A team's new name reaches the other team
        teammate.put(f"/matches/{match.pk}/team-name", {"name": "Baseliners"})
        self.assertEqual(opponent.get(f"/matches/{match.pk}")["teams"][0]["name"], "Baseliners")

        # An opponent claims a win and the real winners reject it, which leaves
        # no result and no rating change
        room = opponent.report(match.pk, my_win(rooms[opponent]))
        self.assertEqual(room["status"], "awaiting_confirmation")
        room = teammate.reject(match.pk)
        self.assertEqual(room["status"], "awaiting_scores")
        self.assertEqual([team["score"] for team in room["teams"]], [None, None])
        self.assertEqual(opponent.get("/games")[0]["my_rating"], 1500)

        # The right result concludes when all three others have confirmed it
        winner.report(match.pk, my_win(rooms[winner]))
        for player in (teammate, opponent):
            self.assertEqual(player.confirm(match.pk)["status"], "awaiting_confirmation")
        room = other_opponent.confirm(match.pk)
        self.assertEqual(room["status"], "concluded")

        # 1558 is 1500 + 24 * (26.964295 - 3 * 8.177963), from the rating tests
        self.assertEqual(
            [
                [(player["rating_after"], player["rating_delta"]) for player in team["players"]]
                for team in room["teams"]
            ],
            [[(1558, 58)] * 2, [(1464, -36)] * 2],
        )
        self.assertEqual(winner.status(), NOT_SEARCHING)

    def test_matches_in_one_queue_stay_separate(self):
        alice, bob = self.logged_in("alice"), self.logged_in("bob")
        carol, dave = self.logged_in("carol"), self.logged_in("dave")
        for player in (alice, bob):
            player.join(self.singles.pk)
        [first] = tick()
        for player in (carol, dave):
            player.join(self.singles.pk)
        [second] = tick()

        # The first result concludes the first match and nothing else
        self.assertEqual(self.play(alice, bob, first.pk)["status"], "concluded")
        room = carol.get("/matches/current")
        self.assertEqual((room["id"], room["status"]), (second.pk, "awaiting_scores"))
        self.assertEqual(carol.get("/games")[0]["my_rating"], 1500)

        # The second one still plays out, and leaves the first one's ratings alone
        self.assertEqual(self.play(carol, dave, second.pk)["status"], "concluded")
        self.assertEqual(alice.get("/games")[0]["my_rating"], 1583)
        self.assertEqual(carol.get("/games")[0]["my_rating"], 1583)

    def test_rematch_waits_until_it_is_fair_enough(self):
        alice, bob = self.logged_in("alice"), self.logged_in("bob")
        alice.join(self.singles.pk)
        bob.join(self.singles.pk)
        [match] = tick()
        self.play(alice, bob, match.pk)

        # Two new players could start at once, but Alice has pulled ahead
        alice.join(self.singles.pk)
        bob.join(self.singles.pk)
        self.assertEqual(tick(), [])
        self.assertEqual(alice.status()["status"], "searching")
        ratings = Rating.objects.filter(game=self.singles.game).order_by("mu")
        wait = required_wait(fairness([[(rating.mu, rating.sigma)] for rating in ratings]))
        self.assertGreater(wait, timedelta(seconds=1))

        self.clock.shift(wait - timedelta(seconds=1))
        for player in (alice, bob):
            self.assertIs(player.heartbeat()["ticket"]["is_active"], True)
        self.assertEqual(tick(), [])

        self.clock.shift(timedelta(seconds=1))
        [rematch] = tick()

        self.assertNotEqual(rematch.pk, match.pk)
        self.assertEqual(alice.get("/matches/current")["id"], rematch.pk)
        self.assertEqual(bob.get("/matches/current")["id"], rematch.pk)

    def test_paused_search_waits_for_its_player_to_come_back(self):
        alice, bob = self.logged_in("alice"), self.logged_in("bob")
        alice.join(self.singles.pk)

        # Alice's tab has gone quiet by the time Bob arrives
        self.clock.shift(KEEP_ALIVE_TIME + timedelta(seconds=1))
        bob.join(self.singles.pk)
        self.assertEqual(tick(), [])
        self.assertIs(alice.status()["ticket"]["is_active"], False)

        # A heartbeat doesn't bring the search back
        self.assertIs(alice.heartbeat()["ticket"]["is_active"], False)
        self.assertEqual(tick(), [])

        # Joining again does, and starts the wait over
        ticket = alice.join(self.singles.pk)["ticket"]
        self.assertIs(ticket["is_active"], True)
        self.assertEqual(ticket["waited_seconds"], 0)

        [match] = tick()

        self.assertEqual(alice.status()["current_match_id"], match.pk)
        self.assertEqual(bob.status()["current_match_id"], match.pk)
