from datetime import datetime, timedelta
from http import HTTPStatus
from unittest import mock

from django.core.serializers.json import DjangoJSONEncoder
from django.db import DatabaseError, connection
from django.test import TestCase
from django.test.utils import CaptureQueriesContext
from django.utils import timezone

from matchmaking import matchmaker, scoring
from matchmaking.api import api
from matchmaking.api.common import queue_ref
from matchmaking.api.testing import csrf_client, make_match, make_queue, make_user
from matchmaking.models import Match, Queue, Rating, Score
from matchmaking.ratings import (
    DEFAULT_MU,
    DEFAULT_SIGMA,
    display_delta,
    display_rating,
    is_provisional,
)

UNAUTHORIZED = {"code": "unauthorized", "detail": "Unauthorized"}
CSRF_FAILED = {
    "code": "csrf_failed",
    "detail": "CSRF check failed. Fetch /api/v1/auth/csrf and retry.",
}
NOT_FOUND = {"code": "not_found", "detail": "Not Found"}

# The session and the user, which the middleware loads for every request. Query
# budgets don't count them.
MIDDLEWARE_QUERIES = 2

CURRENT_URL = "/api/v1/matches/current"


def match_url(match_id, action: str = "") -> str:
    return f"/api/v1/matches/{match_id}{action}"


def iso(moment: datetime) -> str:
    """A datetime as the API sends it."""
    return DjangoJSONEncoder().default(moment)


def result(*scores: int) -> dict:
    """A `ScoresIn` body with each team's score, in team order."""
    return {"scores": [{"team_index": index, "score": score} for index, score in enumerate(scores)]}


def pairs(*scores: tuple[int, int]) -> dict:
    """A `ScoresIn` body from (team index, score) pairs."""
    return {"scores": [{"team_index": index, "score": score} for index, score in scores]}


class MatchTestCase(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.singles = make_queue("Tennis", "Singles", [1, 1])
        cls.doubles = make_queue("Tennis", "Doubles", [2, 2])
        cls.tennis = cls.singles.game
        cls.alice, cls.bob = make_user("alice"), make_user("bob")
        cls.carol, cls.dave = make_user("carol"), make_user("dave")
        cls.eve = make_user("eve")  # in no match

    def setUp(self):
        self.client = csrf_client(self.alice)

    def as_user(self, user) -> dict:
        """Send a request as `user`, e.g. `self.get(match.pk, **self.as_user(self.bob))`."""
        return {"client": csrf_client(user)}

    def assert_queries(self, budget: int):
        return self.assertNumQueries(budget + MIDDLEWARE_QUERIES)

    def get(self, match_id, client=None):
        return (client or self.client).get(match_url(match_id))

    def get_current(self, client=None):
        return (client or self.client).get(CURRENT_URL)

    def rename(self, match_id, name, client=None, **headers):
        return (client or self.client).put(
            match_url(match_id, "/team-name"),
            {"name": name},
            content_type="application/json",
            headers=headers,
        )

    def send_scores(self, action: str, match_id, body, client=None, **headers):
        return (client or self.client).post(
            match_url(match_id, action), body, content_type="application/json", headers=headers
        )

    def report(self, match_id, body, client=None, **headers):
        return self.send_scores("/scores", match_id, body, client, **headers)

    def confirm(self, match_id, body, client=None, **headers):
        return self.send_scores("/scores/confirm", match_id, body, client, **headers)

    def reject(self, match_id, body, client=None, **headers):
        return self.send_scores("/scores/reject", match_id, body, client, **headers)

    def assert_ok(self, response) -> dict:
        self.assertEqual(response.status_code, HTTPStatus.OK, response.content)
        return response.json()

    def assert_error(self, response, status: int, code: str):
        self.assertEqual(response.status_code, status, response.content)
        self.assertEqual(response.json()["code"], code)

    def assert_team_mismatch(self, response):
        self.assertEqual(response.status_code, HTTPStatus.UNPROCESSABLE_CONTENT)
        self.assertEqual(
            response.json(),
            {
                "code": "validation_error",
                "detail": "Invalid input",
                "errors": [
                    {
                        "loc": ["body", "payload", "scores"],
                        "msg": "List the score of each team in the match exactly once.",
                        "type": "team_mismatch",
                    }
                ],
            },
        )

    def assert_field_error(self, response, loc: list, error_type: str):
        self.assertEqual(response.status_code, HTTPStatus.UNPROCESSABLE_CONTENT)
        body = response.json()
        self.assertEqual(body["code"], "validation_error")
        [error] = body["errors"]
        self.assertEqual((error["loc"], error["type"]), (loc, error_type))

    def stored(self, match: Match) -> list[tuple]:
        """Each player's row: (username, team, team name, score, confirmed), by `score_id`."""
        return [
            (score.user.username, score.team, score.team_name, score.score, score.score_confirmed)
            for score in Score.objects.filter(match=match).select_related("user").order_by("pk")
        ]

    def stored_match(self, match: Match) -> tuple:
        """The match's (has_concluded, concluded_at) and each player's (mu, sigma)."""
        match.refresh_from_db()
        ratings = Rating.objects.filter(game=match.queue.game).order_by("pk")
        return (
            match.has_concluded,
            match.concluded_at,
            [(rating.user_id, rating.mu, rating.sigma) for rating in ratings],
        )

    def player(
        self, user, confirmed=False, rating_after=None, provisional=None, rating_delta=None
    ) -> dict:
        return {
            "user": {"id": user.pk, "username": user.username},
            "score_confirmed": confirmed,
            "rating_after": rating_after,
            "provisional": provisional,
            "rating_delta": rating_delta,
        }

    def singles_match(self, **kwargs) -> Match:
        """Alice (team 0) against Bob (team 1)."""
        return make_match(self.singles, [[self.alice], [self.bob]], **kwargs)

    def doubles_match(self, **kwargs) -> Match:
        """Alice and Bob (team 0) against Carol and Dave (team 1)."""
        return make_match(self.doubles, [[self.alice, self.bob], [self.carol, self.dave]], **kwargs)


class GetMatchTests(MatchTestCase):
    def test_match(self):
        created_at = timezone.now().replace(microsecond=123_456)
        match = self.singles_match(created_at=created_at)
        self.assertEqual(
            self.assert_ok(self.get(match.pk, **self.as_user(self.bob))),
            {
                "id": match.pk,
                "queue": queue_ref(self.singles),
                "created_at": iso(created_at),
                "status": "awaiting_scores",
                "my_team_index": 1,
                "needs_my_confirmation": False,
                "teams": [
                    {
                        "index": 0,
                        "name": "Team of alice",
                        "score": None,
                        "players": [self.player(self.alice)],
                    },
                    {
                        "index": 1,
                        "name": "Team of bob",
                        "score": None,
                        "players": [self.player(self.bob)],
                    },
                ],
            },
        )

    def test_awaiting_confirmation(self):
        match = self.singles_match(scores=[6, 3], confirmed=[self.alice])
        body = self.assert_ok(self.get(match.pk, **self.as_user(self.bob)))
        self.assertEqual(body["status"], "awaiting_confirmation")
        self.assertIs(body["needs_my_confirmation"], True)
        self.assertEqual(
            body["teams"],
            [
                {
                    "index": 0,
                    "name": "Team of alice",
                    "score": 6,
                    "players": [self.player(self.alice, confirmed=True)],
                },
                {
                    "index": 1,
                    "name": "Team of bob",
                    "score": 3,
                    "players": [self.player(self.bob)],
                },
            ],
        )
        # The reporter has already confirmed
        body = self.assert_ok(self.get(match.pk))
        self.assertEqual((body["my_team_index"], body["needs_my_confirmation"]), (0, False))

    def test_concluded(self):
        match = self.singles_match(
            scores=[6, 3],
            confirmed=[self.alice, self.bob],
            concluded=True,
            rating_changes={self.alice: (28.0, 3.5), self.bob: (22.0, 7.5)},
        )
        body = self.assert_ok(self.get(match.pk))
        self.assertEqual(body["status"], "concluded")
        self.assertIs(body["needs_my_confirmation"], False)
        # Displayed ratings: 1500 + 24 * (mu - 3 * sigma); a new player shows
        # 1500. A sigma above PROVISIONAL_SIGMA (6.25) is provisional.
        self.assertEqual(
            [team["players"] for team in body["teams"]],
            [
                [
                    self.player(
                        self.alice,
                        confirmed=True,
                        rating_after=1920,
                        provisional=False,
                        rating_delta=420,
                    )
                ],
                [
                    self.player(
                        self.bob,
                        confirmed=True,
                        rating_after=1488,
                        provisional=True,
                        rating_delta=-12,
                    )
                ],
            ],
        )

    def test_rated_before_sigmas_were_stored(self):
        match = self.singles_match(
            scores=[6, 3],
            confirmed=[self.alice, self.bob],
            concluded=True,
            rating_changes={self.alice: (28.0, 7.0), self.bob: (22.0, 7.5)},
        )
        Score.objects.filter(match=match).update(sigma_before=None, sigma_after=None)
        body = self.assert_ok(self.get(match.pk))
        for team in body["teams"]:
            [player] = team["players"]
            self.assertEqual(
                (player["rating_after"], player["provisional"], player["rating_delta"]),
                (None, None, None),
            )

    def test_partial_report(self):
        # Left by the old per-team endpoint
        match = self.singles_match(scores=[6, None], confirmed=[self.alice])
        body = self.assert_ok(self.get(match.pk))
        self.assertEqual(body["status"], "awaiting_scores")
        self.assertEqual([team["score"] for team in body["teams"]], [6, None])
        self.assertIs(body["needs_my_confirmation"], False)

    def test_team_name_is_plain_text(self):
        match = self.singles_match()
        name = "<img src=x onerror=alert(1)> & co"
        Score.objects.filter(match=match, team=0).update(team_name=name)
        self.assertEqual(self.assert_ok(self.get(match.pk))["teams"][0]["name"], name)

    def test_default_team_names(self):
        match = self.singles_match()
        Score.objects.filter(match=match, team=0).update(team_name="")
        Score.objects.filter(match=match, team=1).update(team_name="  ")
        body = self.assert_ok(self.get(match.pk))
        self.assertEqual([team["name"] for team in body["teams"]], ["Team 1", "Team 2"])

    def test_order(self):
        # Teams by index and players by score_id, whatever order the rows were
        # written in. A team's first row counts.
        match = Match.objects.create(queue=self.doubles, timestamp=timezone.now())
        for user, team, name, score in [
            (self.dave, 1, "Dave's", 3),
            (self.alice, 0, "Alice's", 6),
            (self.carol, 1, "Carol's", 4),
            (self.bob, 0, "Bob's", 6),
        ]:
            Score.objects.create(match=match, user=user, team=team, team_name=name, score=score)
        with CaptureQueriesContext(connection) as queries:
            body = self.assert_ok(self.get(match.pk))
        self.assertEqual(
            [
                (
                    team["index"],
                    team["name"],
                    team["score"],
                    [p["user"]["id"] for p in team["players"]],
                )
                for team in body["teams"]
            ],
            [
                (0, "Alice's", 6, [self.alice.pk, self.bob.pk]),
                (1, "Dave's", 3, [self.dave.pk, self.carol.pk]),
            ],
        )
        # SQLite returns a match's rows by key anyway, so only the SQL shows that
        # `score_id` decides the order within a team
        self.assertIn(
            'ORDER BY "matchmaking_score"."team" ASC, "matchmaking_score"."score_id" ASC',
            "\n".join(query["sql"] for query in queries),
        )

    def test_query_budget(self):
        match = self.doubles_match(
            scores=[6, 3],
            confirmed=[self.alice, self.bob, self.carol, self.dave],
            concluded=True,
            rating_changes={self.alice: (28.0, 7.0), self.dave: (22.0, 7.5)},
        )
        self.singles_match()
        with self.assert_queries(2):
            response = self.get(match.pk)
        self.assertEqual(response.status_code, HTTPStatus.OK)

    def test_not_a_player(self):
        match = self.singles_match()
        for match_id in (match.pk, 999, 0, -1, 2**63, 10**30):
            with self.subTest(match_id=match_id):
                response = self.get(match_id, **self.as_user(self.eve))
                self.assertEqual(response.status_code, HTTPStatus.NOT_FOUND)
                self.assertEqual(response.json(), NOT_FOUND)

    def test_match_id_not_an_integer(self):
        response = self.get("abc")
        self.assert_field_error(response, ["path", "match_id"], "int_parsing")

    def test_trailing_slash(self):
        # Not an API URL at all: Django's own 404 page
        match = self.singles_match()
        response = self.client.get(match_url(match.pk, "/"))
        self.assertEqual(response.status_code, HTTPStatus.NOT_FOUND)
        self.assertNotEqual(response.get("Content-Type"), "application/json")

    def test_anonymous(self):
        match = self.singles_match()
        for match_id in (match.pk, 999, "abc"):
            with self.subTest(match_id=match_id):
                response = self.get(match_id, client=csrf_client())
                self.assertEqual(response.status_code, HTTPStatus.UNAUTHORIZED)
                self.assertEqual(response.json(), UNAUTHORIZED)


class CurrentMatchTests(MatchTestCase):
    def test_newest_unconcluded_match(self):
        now = timezone.now()
        self.singles_match(created_at=now - timedelta(minutes=5))
        newest = self.doubles_match(created_at=now)
        self.singles_match(created_at=now + timedelta(minutes=5), scores=[1, 0], concluded=True)
        make_match(self.singles, [[self.bob], [self.carol]], created_at=now + timedelta(minutes=9))

        body = self.assert_ok(self.get_current())
        self.assertEqual(body, self.assert_ok(self.get(newest.pk)))
        self.assertEqual(body["id"], newest.pk)

    def test_same_creation_time(self):
        now = timezone.now()
        self.singles_match(created_at=now)
        newer = self.doubles_match(created_at=now)
        self.assertEqual(self.assert_ok(self.get_current())["id"], newer.pk)

    def test_no_current_match(self):
        self.singles_match(scores=[1, 0], concluded=True)
        make_match(self.singles, [[self.bob], [self.carol]])
        response = self.get_current()
        self.assertEqual(response.status_code, HTTPStatus.NOT_FOUND)
        self.assertEqual(
            response.json(),
            {"code": "no_current_match", "detail": "You have no unconcluded match."},
        )

    def test_query_budget(self):
        self.doubles_match()
        self.singles_match()
        with self.assert_queries(2):
            response = self.get_current()
        self.assertEqual(response.status_code, HTTPStatus.OK)

    def test_anonymous(self):
        response = self.get_current(client=csrf_client())
        self.assertEqual(response.status_code, HTTPStatus.UNAUTHORIZED)
        self.assertEqual(response.json(), UNAUTHORIZED)


class RenameTests(MatchTestCase):
    def test_rename(self):
        match = self.doubles_match()
        body = self.assert_ok(self.rename(match.pk, "  The Aces  "))
        self.assertEqual([team["name"] for team in body["teams"]], ["The Aces", "Team of carol"])
        self.assertEqual(body, self.assert_ok(self.get(match.pk)))
        # Every row of my team, and only my team
        self.assertEqual(
            [(username, team_name) for username, _, team_name, _, _ in self.stored(match)],
            [
                ("alice", "The Aces"),
                ("bob", "The Aces"),
                ("carol", "Team of carol"),
                ("dave", "Team of carol"),
            ],
        )

    def test_other_team(self):
        match = self.doubles_match()
        body = self.assert_ok(self.rename(match.pk, "Underdogs", **self.as_user(self.dave)))
        self.assertEqual([team["name"] for team in body["teams"]], ["Team of alice", "Underdogs"])

    def test_same_name_again(self):
        match = self.singles_match()
        first = self.assert_ok(self.rename(match.pk, "The Aces"))
        self.assertEqual(self.assert_ok(self.rename(match.pk, "The Aces")), first)

    def test_plain_text(self):
        match = self.singles_match()
        name = '"><script>alert(1)</script>'
        body = self.assert_ok(self.rename(match.pk, name))
        self.assertEqual(body["teams"][0]["name"], name)

    def test_awaiting_confirmation(self):
        match = self.singles_match(scores=[6, 3], confirmed=[self.alice])
        body = self.assert_ok(self.rename(match.pk, "The Aces"))
        self.assertEqual(body["status"], "awaiting_confirmation")
        self.assertEqual(
            self.stored(match),
            [("alice", 0, "The Aces", 6, True), ("bob", 1, "Team of bob", 3, False)],
        )

    def test_concluded(self):
        match = self.singles_match(scores=[6, 3], confirmed=[self.alice, self.bob], concluded=True)
        before = self.stored(match)
        response = self.rename(match.pk, "The Aces")
        self.assertEqual(response.status_code, HTTPStatus.CONFLICT)
        self.assertEqual(
            response.json(), {"code": "match_concluded", "detail": "The match has concluded."}
        )
        self.assertEqual(self.stored(match), before)

    def test_longest_name(self):
        match = self.singles_match()
        body = self.assert_ok(self.rename(match.pk, "x" * 100))
        self.assertEqual(body["teams"][0]["name"], "x" * 100)

    def test_invalid_name(self):
        match = self.singles_match()
        before = self.stored(match)
        loc = ["body", "payload", "name"]
        for name, error_type in [
            ("", "string_too_short"),
            ("   ", "string_too_short"),
            ("x" * 101, "string_too_long"),
            (None, "string_type"),
            (7, "string_type"),
        ]:
            with self.subTest(name=name):
                self.assert_field_error(self.rename(match.pk, name), loc, error_type)
        url = match_url(match.pk, "/team-name")
        response = self.client.put(url, {}, content_type="application/json")
        self.assert_field_error(response, loc, "missing")
        self.assert_field_error(self.client.put(url), ["body", "payload"], "missing")
        self.assertEqual(self.stored(match), before)

    def test_match_id_not_an_integer(self):
        response = self.rename("abc", "The Aces")
        self.assert_field_error(response, ["path", "match_id"], "int_parsing")

    def test_csrf(self):
        match = self.singles_match()
        before = self.stored(match)
        for match_id in (match.pk, 999):
            with self.subTest(match_id=match_id):
                response = self.rename(match_id, "The Aces", x_csrftoken="")
                self.assertEqual(response.status_code, HTTPStatus.FORBIDDEN)
                self.assertEqual(response.json(), CSRF_FAILED)
        self.assertEqual(self.stored(match), before)

    def test_anonymous(self):
        match = self.singles_match()
        response = self.rename(match.pk, "The Aces", client=csrf_client())
        self.assertEqual(response.status_code, HTTPStatus.UNAUTHORIZED)
        self.assertEqual(response.json(), UNAUTHORIZED)


class ReportTests(MatchTestCase):
    def test_report(self):
        match = self.singles_match()
        body = self.assert_ok(self.report(match.pk, result(6, 3)))
        self.assertEqual(body["status"], "awaiting_confirmation")
        self.assertIs(body["needs_my_confirmation"], False)
        self.assertEqual(
            [(team["score"], team["players"]) for team in body["teams"]],
            [(6, [self.player(self.alice, confirmed=True)]), (3, [self.player(self.bob)])],
        )
        self.assertEqual(body, self.assert_ok(self.get(match.pk)))
        # Bob is asked to confirm
        self.assertIs(
            self.assert_ok(self.get(match.pk, **self.as_user(self.bob)))["needs_my_confirmation"],
            True,
        )

    def test_any_order(self):
        match = self.singles_match()
        self.assert_ok(self.report(match.pk, pairs((1, 3), (0, 6)), **self.as_user(self.bob)))
        self.assertEqual(
            self.stored(match),
            [("alice", 0, "Team of alice", 6, False), ("bob", 1, "Team of bob", 3, True)],
        )

    def test_every_row_of_each_team(self):
        match = self.doubles_match()
        self.assert_ok(self.report(match.pk, result(6, 3), **self.as_user(self.carol)))
        self.assertEqual(
            [
                (username, score, confirmed)
                for username, _, _, score, confirmed in self.stored(match)
            ],
            [("alice", 6, False), ("bob", 6, False), ("carol", 3, True), ("dave", 3, False)],
        )

    def test_overwrites_partial_report(self):
        # Left by the old per-team endpoint, which also confirmed for its callers
        match = self.doubles_match(scores=[None, 4], confirmed=[self.bob, self.carol])
        body = self.assert_ok(self.report(match.pk, result(6, 3)))
        self.assertEqual(body["status"], "awaiting_confirmation")
        # Everyone else has to confirm the new result
        self.assertEqual(
            [
                (username, score, confirmed)
                for username, _, _, score, confirmed in self.stored(match)
            ],
            [("alice", 6, True), ("bob", 6, False), ("carol", 3, False), ("dave", 3, False)],
        )

    def test_zero_and_largest_scores(self):
        match = self.singles_match()
        body = self.assert_ok(self.report(match.pk, result(0, 2_147_483_647)))
        self.assertEqual([team["score"] for team in body["teams"]], [0, 2_147_483_647])

    def test_already_reported(self):
        match = self.singles_match(scores=[6, 3], confirmed=[self.bob])
        before = self.stored(match)
        response = self.report(match.pk, result(3, 6))
        self.assertEqual(response.status_code, HTTPStatus.CONFLICT)
        self.assertEqual(
            response.json(),
            {
                "code": "scores_already_reported",
                "detail": "The scores have already been reported. Reject them to report different ones.",
            },
        )
        self.assertEqual(self.stored(match), before)

    def test_concluded(self):
        match = self.singles_match(scores=[6, 3], confirmed=[self.alice, self.bob], concluded=True)
        before = self.stored(match)
        self.assert_error(
            self.report(match.pk, result(3, 6)), HTTPStatus.CONFLICT, "match_concluded"
        )
        self.assertEqual(self.stored(match), before)

    def test_team_mismatch(self):
        match = self.singles_match(scores=[6, None], confirmed=[self.alice])
        before = self.stored(match)
        for body in [
            pairs((0, 6)),  # a team is missing
            pairs((0, 6), (0, 6), (1, 3)),  # a team twice
            pairs((0, 6), (1, 3), (1, 4)),
            pairs((0, 6), (2, 3)),  # no such team
            pairs((0, 6), (1, 3), (2, 1)),
        ]:
            with self.subTest(body=body):
                self.assert_team_mismatch(self.report(match.pk, body))
        self.assertEqual(self.stored(match), before)

    def test_invalid_body(self):
        match = self.singles_match()
        before = self.stored(match)
        url = match_url(match.pk, "/scores")
        for body, loc, error_type in [
            ({}, ["body", "payload", "scores"], "missing"),
            ({"scores": []}, ["body", "payload", "scores"], "too_short"),
            ({"scores": None}, ["body", "payload", "scores"], "list_type"),
            (result(-1, 3), ["body", "payload", "scores", 0, "score"], "greater_than_equal"),
            (result(6, 2**31), ["body", "payload", "scores", 1, "score"], "less_than_equal"),
            (pairs((-1, 6)), ["body", "payload", "scores", 0, "team_index"], "greater_than_equal"),
            (
                {"scores": [{"team_index": 0, "score": "six"}]},
                ["body", "payload", "scores", 0, "score"],
                "int_parsing",
            ),
            (
                {"scores": [{"team_index": 0}]},
                ["body", "payload", "scores", 0, "score"],
                "missing",
            ),
        ]:
            with self.subTest(body=body):
                response = self.client.post(url, body, content_type="application/json")
                self.assert_field_error(response, loc, error_type)
        response = self.client.generic("POST", url)  # no body at all
        self.assert_field_error(response, ["body", "payload"], "missing")
        self.assertEqual(self.stored(match), before)

    def test_match_id_not_an_integer(self):
        response = self.report("abc", result(6, 3))
        self.assert_field_error(response, ["path", "match_id"], "int_parsing")

    def test_csrf(self):
        match = self.singles_match()
        before = self.stored(match)
        for match_id in (match.pk, 999):
            with self.subTest(match_id=match_id):
                response = self.report(match_id, result(6, 3), x_csrftoken="")
                self.assertEqual(response.status_code, HTTPStatus.FORBIDDEN)
                self.assertEqual(response.json(), CSRF_FAILED)
        self.assertEqual(self.stored(match), before)

    def test_anonymous(self):
        match = self.singles_match()
        response = self.report(match.pk, result(6, 3), client=csrf_client())
        self.assertEqual(response.status_code, HTTPStatus.UNAUTHORIZED)
        self.assertEqual(response.json(), UNAUTHORIZED)


class ConfirmTests(MatchTestCase):
    def test_confirm(self):
        match = self.doubles_match(scores=[6, 3], confirmed=[self.alice])
        body = self.assert_ok(self.confirm(match.pk, result(6, 3), **self.as_user(self.dave)))
        self.assertEqual(body["status"], "awaiting_confirmation")
        self.assertIs(body["needs_my_confirmation"], False)
        self.assertEqual(
            [(username, confirmed) for username, _, _, _, confirmed in self.stored(match)],
            [("alice", True), ("bob", False), ("carol", False), ("dave", True)],
        )
        self.assertFalse(self.stored_match(match)[0])

    def test_last_confirmation_concludes(self):
        match = self.singles_match(scores=[6, 3], confirmed=[self.alice])
        now = timezone.now().replace(microsecond=0)
        with mock.patch("django.utils.timezone.now", return_value=now):
            body = self.assert_ok(self.confirm(match.pk, result(6, 3), **self.as_user(self.bob)))
        self.assertEqual(body["status"], "concluded")
        self.assertIs(body["needs_my_confirmation"], False)

        match.refresh_from_db()
        self.assertEqual((match.has_concluded, match.concluded_at), (True, now))
        alice = Rating.objects.get(user=self.alice, game=self.tennis)
        bob = Rating.objects.get(user=self.bob, game=self.tennis)
        self.assertGreater(alice.mu, DEFAULT_MU)
        self.assertLess(bob.mu, DEFAULT_MU)
        expected = []
        for rating in (alice, bob):
            delta = display_rating(rating.mu, rating.sigma) - display_rating(
                DEFAULT_MU, DEFAULT_SIGMA
            )
            expected.append(
                (display_rating(rating.mu, rating.sigma), is_provisional(rating.sigma), delta)
            )
        self.assertEqual(
            [
                (player["rating_after"], player["provisional"], player["rating_delta"])
                for team in body["teams"]
                for player in team["players"]
            ],
            expected,
        )
        self.assertGreater(expected[0][2], 0)
        self.assertLess(expected[1][2], 0)
        # The stored values give the same delta
        score = Score.objects.get(match=match, user=self.alice)
        self.assertEqual(
            display_delta(
                rating_after=score.rating_after,
                rating_delta=score.rating_delta,
                sigma_before=score.sigma_before,
                sigma_after=score.sigma_after,
            ),
            expected[0][2],
        )

    def test_every_player_confirms(self):
        # Teammates too
        match = self.doubles_match(scores=[6, 3], confirmed=[self.alice])
        for user in (self.carol, self.dave):
            self.confirm(match.pk, result(6, 3), **self.as_user(user))
        self.assertFalse(self.stored_match(match)[0])
        body = self.assert_ok(self.confirm(match.pk, result(6, 3), **self.as_user(self.bob)))
        self.assertEqual(body["status"], "concluded")

    def test_already_confirmed(self):
        match = self.singles_match(scores=[6, 3], confirmed=[self.alice])
        before = self.stored(match)
        body = self.assert_ok(self.confirm(match.pk, result(6, 3)))
        self.assertEqual(body["status"], "awaiting_confirmation")
        self.assertEqual(self.stored(match), before)

    def test_concludes_a_fully_confirmed_match(self):
        # Left by an old crash or the old endpoints
        match = self.singles_match(scores=[6, 3], confirmed=[self.alice, self.bob])
        body = self.assert_ok(self.confirm(match.pk, result(6, 3)))
        self.assertEqual(body["status"], "concluded")

    def test_scores_not_reported(self):
        for scores in ([None, None], [6, None]):
            with self.subTest(scores=scores):
                match = self.singles_match(scores=scores, confirmed=[self.alice])
                before = self.stored(match)
                response = self.confirm(match.pk, result(6, 3), **self.as_user(self.bob))
                self.assertEqual(response.status_code, HTTPStatus.CONFLICT)
                self.assertEqual(
                    response.json(),
                    {
                        "code": "scores_not_reported",
                        "detail": "The scores haven't been reported yet.",
                    },
                )
                self.assertEqual(self.stored(match), before)

    def test_scores_changed(self):
        # Alice reports 11-7. Bob rejects it and reports 7-11, while Alice's
        # screen still shows 11-7.
        match = self.singles_match()
        bob = self.as_user(self.bob)
        self.assert_ok(self.report(match.pk, result(11, 7)))
        self.assert_ok(self.reject(match.pk, result(11, 7), **bob))
        self.assert_ok(self.report(match.pk, result(7, 11), **bob))
        before = self.stored(match)

        response = self.confirm(match.pk, result(11, 7))
        self.assertEqual(response.status_code, HTTPStatus.CONFLICT)
        self.assertEqual(
            response.json(),
            {
                "code": "scores_changed",
                "detail": "The scores have changed since you loaded the match.",
            },
        )
        self.assertEqual(self.stored(match), before)
        self.assertFalse(self.stored_match(match)[0])
        # Seeing the new result, Alice can confirm it
        body = self.assert_ok(self.confirm(match.pk, result(7, 11)))
        self.assertEqual(body["status"], "concluded")

    def test_team_mismatch(self):
        match = self.singles_match(scores=[6, 3], confirmed=[self.alice])
        before = self.stored(match)
        for body in [pairs((0, 6)), pairs((0, 6), (0, 6), (1, 3)), pairs((0, 6), (2, 3))]:
            with self.subTest(body=body):
                self.assert_team_mismatch(self.confirm(match.pk, body, **self.as_user(self.bob)))
        self.assertEqual(self.stored(match), before)

    def test_after_conclusion(self):
        match = self.singles_match(scores=[6, 3], confirmed=[self.alice])
        bob = self.as_user(self.bob)
        with mock.patch.object(
            matchmaker, "update_ratings", wraps=matchmaker.update_ratings
        ) as update_ratings:
            concluded = self.assert_ok(self.confirm(match.pk, result(6, 3), **bob))
            after = (self.stored(match), self.stored_match(match))

            # Retries of the final result change nothing
            self.assertEqual(self.assert_ok(self.confirm(match.pk, result(6, 3), **bob)), concluded)
            self.assertEqual(
                self.assert_ok(self.confirm(match.pk, pairs((1, 3), (0, 6)), **bob)), concluded
            )
            self.assert_ok(self.confirm(match.pk, result(6, 3)))

            # Any other result is outdated
            for body in [result(3, 6), pairs((0, 6)), pairs((0, 6), (1, 3), (2, 0))]:
                with self.subTest(body=body):
                    response = self.confirm(match.pk, body, **bob)
                    self.assertEqual(response.status_code, HTTPStatus.CONFLICT)
                    self.assertEqual(
                        response.json(),
                        {"code": "match_concluded", "detail": "The match has concluded."},
                    )
        update_ratings.assert_called_once()
        self.assertEqual((self.stored(match), self.stored_match(match)), after)

    def test_creates_missing_ratings(self):
        match = self.singles_match(scores=[6, 3], confirmed=[self.alice])
        Rating.objects.filter(user=self.bob).delete()
        self.assert_ok(self.confirm(match.pk, result(6, 3), **self.as_user(self.bob)))
        self.assertLess(Rating.objects.get(user=self.bob, game=self.tennis).mu, DEFAULT_MU)

    def test_two_requests_conclude_once(self):
        # Without row locks, two requests can both read the match as
        # unconcluded and fully confirmed. Only the first one rates it.
        match = self.singles_match(scores=[6, 3], confirmed=[self.alice, self.bob])
        first, first_scores, _ = scoring.get_match_for_participant(self.alice, match.pk)
        second, second_scores, _ = scoring.get_match_for_participant(self.bob, match.pk)
        scoring.conclude_if_confirmed(first, first_scores)
        concluded = self.stored_match(match)

        with mock.patch.object(matchmaker, "update_ratings") as update_ratings:
            scoring.conclude_if_confirmed(second, second_scores)

        update_ratings.assert_not_called()
        self.assertEqual(self.stored_match(match), concluded)

    def test_leaves_other_matches_open(self):
        match = self.singles_match(scores=[6, 3], confirmed=[self.alice])
        other = make_match(self.singles, [[self.carol], [self.dave]])
        before = self.stored(other)

        self.assert_ok(self.confirm(match.pk, result(6, 3), **self.as_user(self.bob)))

        other.refresh_from_db()
        self.assertFalse(other.has_concluded)
        self.assertIsNone(other.concluded_at)
        self.assertEqual(self.stored(other), before)

    def test_locks_the_players_ratings_in_one_order(self):
        # A player can be in two unconcluded matches of a game, which must not
        # take their ratings in different orders. SQLite has no row locks and
        # returns these rows by key anyway, so only the call and the SQL show it.
        match = self.singles_match(scores=[6, 3], confirmed=[self.alice])
        with (
            mock.patch.object(
                Rating.objects, "select_for_update", wraps=Rating.objects.select_for_update
            ) as lock,
            CaptureQueriesContext(connection) as queries,
        ):
            self.assert_ok(self.confirm(match.pk, result(6, 3), **self.as_user(self.bob)))

        lock.assert_called_once()
        self.assertIn(
            'ORDER BY "matchmaking_rating"."rating_id" ASC',
            "\n".join(query["sql"] for query in queries),
        )

    def test_creates_missing_ratings_in_one_order(self):
        # PostgreSQL keeps a new rating's row locked until the transaction
        # ends, so two conclusions must create the ratings they need in one
        # order too: by user, whatever the team order
        match = make_match(self.singles, [[self.bob], [self.alice]], scores=[6, 3])
        Score.objects.filter(match=match, user=self.bob).update(score_confirmed=True)
        Rating.objects.filter(user__in=[self.alice, self.bob]).delete()
        with mock.patch.object(
            Rating.objects, "get_or_create", wraps=Rating.objects.get_or_create
        ) as create:
            self.assert_ok(self.confirm(match.pk, result(6, 3)))

        created_for = [call.kwargs["user_id"] for call in create.call_args_list]
        self.assertEqual(created_for, sorted([self.alice.pk, self.bob.pk]))
        self.assertEqual(Rating.objects.filter(user__in=[self.alice, self.bob]).count(), 2)

    def test_rolls_back_on_error(self):
        # The confirmation, the conclusion and the ratings are saved together,
        # or not at all
        match = self.singles_match(scores=[6, 3], confirmed=[self.alice])
        before = (self.stored(match), self.stored_match(match))
        with (
            mock.patch.object(matchmaker, "update_ratings", side_effect=DatabaseError),
            self.assertRaises(DatabaseError),
        ):
            self.confirm(match.pk, result(6, 3), **self.as_user(self.bob))
        self.assertEqual((self.stored(match), self.stored_match(match)), before)
        body = self.assert_ok(self.get(match.pk, **self.as_user(self.bob)))
        self.assertEqual(body["status"], "awaiting_confirmation")

    def test_match_id_not_an_integer(self):
        response = self.confirm("abc", result(6, 3))
        self.assert_field_error(response, ["path", "match_id"], "int_parsing")

    def test_invalid_body(self):
        match = self.singles_match(scores=[6, 3], confirmed=[self.alice])
        response = self.confirm(match.pk, {"scores": []}, **self.as_user(self.bob))
        self.assert_field_error(response, ["body", "payload", "scores"], "too_short")

    def test_csrf(self):
        match = self.singles_match(scores=[6, 3], confirmed=[self.alice])
        before = self.stored(match)
        for match_id in (match.pk, 999):
            with self.subTest(match_id=match_id):
                response = self.confirm(
                    match_id, result(6, 3), x_csrftoken="", **self.as_user(self.bob)
                )
                self.assertEqual(response.status_code, HTTPStatus.FORBIDDEN)
                self.assertEqual(response.json(), CSRF_FAILED)
        self.assertEqual(self.stored(match), before)

    def test_anonymous(self):
        match = self.singles_match(scores=[6, 3], confirmed=[self.alice])
        response = self.confirm(match.pk, result(6, 3), client=csrf_client())
        self.assertEqual(response.status_code, HTTPStatus.UNAUTHORIZED)
        self.assertEqual(response.json(), UNAUTHORIZED)


class RejectTests(MatchTestCase):
    def test_reject(self):
        match = self.doubles_match(scores=[6, 3], confirmed=[self.alice, self.carol])
        body = self.assert_ok(self.reject(match.pk, result(6, 3), **self.as_user(self.dave)))
        self.assertEqual(body["status"], "awaiting_scores")
        self.assertEqual([team["score"] for team in body["teams"]], [None, None])
        self.assertEqual(
            [(score, confirmed) for _, _, _, score, confirmed in self.stored(match)],
            [(None, False)] * 4,
        )

    def test_any_player(self):
        # The reporter, to withdraw a mistake, and players who have confirmed
        for user in (self.alice, self.bob):
            with self.subTest(user=user.username):
                match = self.singles_match(scores=[6, 3], confirmed=[self.alice, self.bob])
                body = self.assert_ok(self.reject(match.pk, result(6, 3), **self.as_user(user)))
                self.assertEqual(body["status"], "awaiting_scores")

    def test_report_again(self):
        match = self.singles_match(scores=[6, 3], confirmed=[self.alice])
        self.assert_ok(self.reject(match.pk, result(6, 3), **self.as_user(self.bob)))
        body = self.assert_ok(self.report(match.pk, result(6, 4)))
        self.assertEqual([team["score"] for team in body["teams"]], [6, 4])

    def test_concluded(self):
        match = self.singles_match(scores=[6, 3], confirmed=[self.alice, self.bob], concluded=True)
        before = (self.stored(match), self.stored_match(match))
        response = self.reject(match.pk, result(6, 3))
        self.assertEqual(response.status_code, HTTPStatus.CONFLICT)
        self.assertEqual(
            response.json(), {"code": "match_concluded", "detail": "The match has concluded."}
        )
        self.assertEqual((self.stored(match), self.stored_match(match)), before)

    def test_scores_changed(self):
        # A stale or retried reject never clears a result its sender hasn't seen
        match = self.singles_match(scores=[7, 11], confirmed=[self.bob])
        before = self.stored(match)
        self.assert_error(
            self.reject(match.pk, result(11, 7)), HTTPStatus.CONFLICT, "scores_changed"
        )
        self.assertEqual(self.stored(match), before)

    def test_scores_not_reported(self):
        for scores in ([None, None], [6, None]):
            with self.subTest(scores=scores):
                match = self.singles_match(scores=scores, confirmed=[self.alice])
                before = self.stored(match)
                self.assert_error(
                    self.reject(match.pk, result(6, 3), **self.as_user(self.bob)),
                    HTTPStatus.CONFLICT,
                    "scores_not_reported",
                )
                self.assertEqual(self.stored(match), before)

    def test_team_mismatch(self):
        match = self.singles_match(scores=[6, 3], confirmed=[self.alice])
        before = self.stored(match)
        for body in [pairs((0, 6)), pairs((0, 6), (0, 6), (1, 3)), pairs((0, 6), (2, 3))]:
            with self.subTest(body=body):
                self.assert_team_mismatch(self.reject(match.pk, body, **self.as_user(self.bob)))
        self.assertEqual(self.stored(match), before)

    def test_match_id_not_an_integer(self):
        response = self.reject("abc", result(6, 3))
        self.assert_field_error(response, ["path", "match_id"], "int_parsing")

    def test_invalid_body(self):
        match = self.singles_match(scores=[6, 3], confirmed=[self.alice])
        response = self.reject(match.pk, result(-6, 3), **self.as_user(self.bob))
        self.assert_field_error(
            response, ["body", "payload", "scores", 0, "score"], "greater_than_equal"
        )

    def test_csrf(self):
        match = self.singles_match(scores=[6, 3], confirmed=[self.alice])
        before = self.stored(match)
        for match_id in (match.pk, 999):
            with self.subTest(match_id=match_id):
                response = self.reject(
                    match_id, result(6, 3), x_csrftoken="", **self.as_user(self.bob)
                )
                self.assertEqual(response.status_code, HTTPStatus.FORBIDDEN)
                self.assertEqual(response.json(), CSRF_FAILED)
        self.assertEqual(self.stored(match), before)

    def test_anonymous(self):
        match = self.singles_match(scores=[6, 3], confirmed=[self.alice])
        response = self.reject(match.pk, result(6, 3), client=csrf_client())
        self.assertEqual(response.status_code, HTTPStatus.UNAUTHORIZED)
        self.assertEqual(response.json(), UNAUTHORIZED)


class NotAPlayerTests(MatchTestCase):
    """Other users' matches look exactly like matches that don't exist."""

    def requests(self):
        return {
            "get": lambda match_id, client: self.get(match_id, client),
            "rename": lambda match_id, client: self.rename(match_id, "Eve's", client),
            "report": lambda match_id, client: self.report(match_id, result(1, 2), client),
            "confirm": lambda match_id, client: self.confirm(match_id, result(6, 3), client),
            "reject": lambda match_id, client: self.reject(match_id, result(6, 3), client),
        }

    def test_same_as_unknown_match(self):
        eve = csrf_client(self.eve)
        matches = [
            self.singles_match(),
            self.singles_match(scores=[6, 3], confirmed=[self.alice]),
            self.singles_match(scores=[6, 3], confirmed=[self.alice, self.bob], concluded=True),
        ]
        before = [self.stored(match) for match in matches]
        unknown_ids = [999, 0, -1, 2**63, 10**30]
        for name, send in self.requests().items():
            for match_id in [match.pk for match in matches] + unknown_ids:
                with self.subTest(request=name, match_id=match_id):
                    response = send(match_id, eve)
                    self.assertEqual(response.status_code, HTTPStatus.NOT_FOUND)
                    self.assertEqual(response.json(), NOT_FOUND)
        self.assertEqual([self.stored(match) for match in matches], before)

    def test_no_current_match(self):
        self.singles_match()
        self.assert_error(
            self.get_current(client=csrf_client(self.eve)),
            HTTPStatus.NOT_FOUND,
            "no_current_match",
        )


class RatingUpdateTests(MatchTestCase):
    """`update_ratings` doesn't depend on the order the database returns rows in."""

    def make_match_backwards(self, queue: Queue, teams: list[list]) -> Match:
        """A match whose rows are written last team first, by players in reverse join order."""
        match = Match.objects.create(queue=queue, timestamp=timezone.now())
        for index in reversed(range(len(teams))):
            for user in teams[index]:
                Rating.objects.get_or_create(
                    user=user,
                    game=queue.game,
                    defaults={"mu": DEFAULT_MU, "sigma": DEFAULT_SIGMA},
                )
                Score.objects.create(match=match, user=user, team=index, team_name="Team")
        return match

    def test_winner_gains(self):
        # Bob (team 0) beats Alice, whose row and user come first
        match = self.make_match_backwards(self.singles, [[self.bob], [self.alice]])
        self.assert_ok(self.report(match.pk, result(6, 3)))
        body = self.assert_ok(self.confirm(match.pk, result(6, 3), **self.as_user(self.bob)))
        self.assertEqual(body["status"], "concluded")
        self.assertGreater(Rating.objects.get(user=self.bob).mu, DEFAULT_MU)
        self.assertLess(Rating.objects.get(user=self.alice).mu, DEFAULT_MU)
        [[bob], [alice]] = [team["players"] for team in body["teams"]]
        self.assertGreater(bob["rating_delta"], alice["rating_delta"])

    def test_uneven_teams(self):
        dave = self.dave
        queue = make_queue("Tennis", "One against two", [1, 2])
        match = self.make_match_backwards(queue, [[dave], [self.alice, self.bob]])
        self.assert_ok(self.report(match.pk, result(6, 3), **self.as_user(dave)))
        for user in (self.alice, self.bob):
            body = self.assert_ok(self.confirm(match.pk, result(6, 3), **self.as_user(user)))
        self.assertEqual(body["status"], "concluded")
        self.assertGreater(Rating.objects.get(user=dave).mu, DEFAULT_MU)
        self.assertLess(Rating.objects.get(user=self.alice).mu, DEFAULT_MU)


class MatchesOpenApiTests(TestCase):
    def setUp(self):
        self.schema = api.get_openapi_schema()

    def test_paths(self):
        paths = self.schema["paths"]
        match = "/api/v1/matches/{match_id}"
        changes = {200, 401, 403, 404, 409, 422}
        expected = {
            (CURRENT_URL, "get"): {200, 401, 404},
            (match, "get"): {200, 401, 404, 422},
            (match + "/team-name", "put"): changes,
            (match + "/scores", "post"): changes,
            (match + "/scores/confirm", "post"): changes,
            (match + "/scores/reject", "post"): changes,
        }
        for (url, method), statuses in expected.items():
            with self.subTest(url=url, method=method):
                self.assertEqual(list(paths[url]), [method])
                operation = paths[url][method]
                self.assertEqual(set(operation["responses"]), statuses)
                self.assertEqual(
                    operation["responses"][200]["content"]["application/json"]["schema"],
                    {"$ref": "#/components/schemas/MatchOut"},
                )
                self.assertEqual(operation["tags"], ["matches"])
                self.assertEqual(operation["security"], [{"SessionAuth": []}])
                if url != CURRENT_URL:
                    [parameter] = operation["parameters"]
                    self.assertEqual(
                        (parameter["in"], parameter["name"], parameter["schema"]["type"]),
                        ("path", "match_id", "integer"),
                    )

        for url, body in [
            (match + "/team-name", "TeamNameIn"),
            (match + "/scores", "ScoresIn"),
            (match + "/scores/confirm", "ScoresIn"),
            (match + "/scores/reject", "ScoresIn"),
        ]:
            with self.subTest(url=url):
                [operation] = paths[url].values()
                self.assertEqual(
                    operation["requestBody"]["content"]["application/json"]["schema"],
                    {"$ref": f"#/components/schemas/{body}"},
                )

    def test_schemas(self):
        schemas = self.schema["components"]["schemas"]
        self.assertEqual(
            schemas["MatchStatus"]["enum"],
            ["awaiting_scores", "awaiting_confirmation", "concluded"],
        )
        # Every field is always present, even when it is null
        for name, fields in {
            "MatchOut": [
                "id",
                "queue",
                "created_at",
                "status",
                "my_team_index",
                "needs_my_confirmation",
                "teams",
            ],
            "TeamOut": ["index", "name", "score", "players"],
            "PlayerOut": [
                "user",
                "score_confirmed",
                "rating_after",
                "provisional",
                "rating_delta",
            ],
            "TeamNameIn": ["name"],
            "ScoresIn": ["scores"],
            "TeamScoreIn": ["team_index", "score"],
        }.items():
            with self.subTest(schema=name):
                self.assertEqual(list(schemas[name]["properties"]), fields)
                self.assertEqual(schemas[name]["required"], fields)

        name = schemas["TeamNameIn"]["properties"]["name"]
        self.assertEqual((name["minLength"], name["maxLength"]), (1, 100))
        score = schemas["TeamScoreIn"]["properties"]["score"]
        self.assertEqual((score["minimum"], score["maximum"]), (0, 2_147_483_647))
        self.assertEqual(schemas["ScoresIn"]["properties"]["scores"]["minItems"], 1)
