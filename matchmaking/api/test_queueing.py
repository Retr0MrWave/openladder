from datetime import datetime, timedelta
from http import HTTPStatus
from unittest import mock

from django.core.serializers.json import DjangoJSONEncoder
from django.db import DatabaseError
from django.test import TestCase
from django.utils import timezone

from matchmaking.api import api
from matchmaking.api.common import queue_ref
from matchmaking.api.testing import csrf_client, make_match, make_queue, make_user
from matchmaking.matchmaker import KEEP_ALIVE_TIME
from matchmaking.models import Queue, Rating, Ticket
from matchmaking.ratings import DEFAULT_MU, DEFAULT_SIGMA

UNAUTHORIZED = {"code": "unauthorized", "detail": "Unauthorized"}
CSRF_FAILED = {
    "code": "csrf_failed",
    "detail": "CSRF check failed. Fetch /api/v1/auth/csrf and retry.",
}
NOT_SEARCHING = {"status": "not_searching", "ticket": None, "current_match_id": None}

# The session and the user, which the middleware loads for every request. Query
# budgets don't count them.
MIDDLEWARE_QUERIES = 2

STATUS_URL = "/api/v1/matchmaking/status"
TICKET_URL = "/api/v1/matchmaking/ticket"
HEARTBEAT_URL = "/api/v1/matchmaking/heartbeat"


def iso(moment: datetime) -> str:
    """A datetime as the API sends it."""
    return DjangoJSONEncoder().default(moment)


class QueueingTestCase(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.singles = make_queue("Tennis", "Singles", [1, 1])
        cls.doubles = make_queue("Tennis", "Doubles", [2, 2])
        cls.blitz = make_queue("Chess", "Blitz", [1, 1])
        cls.tennis, cls.chess = cls.singles.game, cls.blitz.game
        cls.alice, cls.bob = make_user("alice"), make_user("bob")

    def setUp(self):
        self.client = csrf_client(self.alice)
        # The time of the requests, unless a test gives another
        self.now = timezone.now().replace(microsecond=123_456)

    def at(self, moment: datetime | None):
        """Run requests as if it were `moment` (default: `self.now`)."""
        return mock.patch("django.utils.timezone.now", return_value=moment or self.now)

    def assert_queries(self, budget: int):
        return self.assertNumQueries(budget + MIDDLEWARE_QUERIES)

    def get_status(self, at=None, client=None):
        with self.at(at):
            return (client or self.client).get(STATUS_URL)

    def join(self, queue_id: int, at=None, client=None, **headers):
        with self.at(at):
            return (client or self.client).put(
                TICKET_URL, {"queue_id": queue_id}, content_type="application/json", headers=headers
            )

    def leave(self, at=None, client=None, **headers):
        with self.at(at):
            return (client or self.client).delete(TICKET_URL, headers=headers)

    def heartbeat(self, at=None, client=None, **headers):
        with self.at(at):
            return (client or self.client).post(HEARTBEAT_URL, headers=headers)

    def make_ticket(self, user, queue: Queue, queued_at: datetime, last_heartbeat_at: datetime):
        return Ticket.objects.create(
            user=user, queue=queue, timestamp=queued_at, upd_timestamp=last_heartbeat_at
        )

    def searching(
        self,
        queue: Queue,
        queued_at: datetime,
        last_heartbeat_at: datetime,
        *,
        waited_seconds: int,
        is_active: bool = True,
        current_match_id: int | None = None,
    ) -> dict:
        """A `searching` status."""
        return {
            "status": "searching",
            "ticket": {
                "queue": queue_ref(queue),
                "queued_at": iso(queued_at),
                "waited_seconds": waited_seconds,
                "last_heartbeat_at": iso(last_heartbeat_at),
                "is_active": is_active,
            },
            "current_match_id": current_match_id,
        }

    def assert_status(self, response, expected: dict):
        self.assertEqual(response.status_code, HTTPStatus.OK)
        self.assertEqual(response.json(), expected)

    def assert_ticket(self, user, queue: Queue, queued_at: datetime, last_heartbeat_at: datetime):
        ticket = Ticket.objects.get(user=user)
        self.assertEqual(
            (ticket.queue, ticket.timestamp, ticket.upd_timestamp),
            (queue, queued_at, last_heartbeat_at),
        )


class StatusTests(QueueingTestCase):
    def test_not_searching(self):
        self.assert_status(self.get_status(), NOT_SEARCHING)

    def test_searching(self):
        queued_at = self.now - timedelta(seconds=95)
        heartbeat_at = self.now - timedelta(seconds=2)
        self.make_ticket(self.alice, self.doubles, queued_at, heartbeat_at)
        self.assert_status(
            self.get_status(),
            self.searching(self.doubles, queued_at, heartbeat_at, waited_seconds=95),
        )

    def test_datetimes(self):
        # UTC with milliseconds; whole seconds are rounded down
        self.make_ticket(self.alice, self.singles, self.now, self.now)
        later = self.now + timedelta(seconds=59, microseconds=999_999)
        ticket = self.get_status(at=later).json()["ticket"]
        expected = self.now.strftime("%Y-%m-%dT%H:%M:%S.123Z")
        self.assertEqual(ticket["queued_at"], expected)
        self.assertEqual(ticket["last_heartbeat_at"], expected)
        self.assertEqual(ticket["waited_seconds"], 59)

    def test_queued_in_the_future(self):
        # E.g. written by a server with a clock that is ahead
        self.make_ticket(self.alice, self.singles, self.now + timedelta(seconds=5), self.now)
        self.assertEqual(self.get_status().json()["ticket"]["waited_seconds"], 0)

    def test_paused(self):
        queued_at = self.now - timedelta(minutes=10)
        heartbeat_at = self.now - timedelta(minutes=5)
        self.make_ticket(self.alice, self.singles, queued_at, heartbeat_at)
        self.assert_status(
            self.get_status(),
            self.searching(
                self.singles, queued_at, heartbeat_at, waited_seconds=600, is_active=False
            ),
        )

    def test_is_active_turns_false_after_keep_alive_time(self):
        self.make_ticket(self.alice, self.singles, self.now, self.now)
        for moment, is_active in [
            (self.now + timedelta(seconds=29), True),
            (self.now + timedelta(seconds=30), True),
            (self.now + timedelta(seconds=30, microseconds=1), False),
            (self.now + timedelta(hours=1), False),
        ]:
            with self.subTest(after=moment - self.now):
                ticket = self.get_status(at=moment).json()["ticket"]
                self.assertIs(ticket["is_active"], is_active)
        self.assertEqual(KEEP_ALIVE_TIME, timedelta(seconds=30))

    def test_not_a_heartbeat(self):
        heartbeat_at = self.now - timedelta(seconds=10)
        self.make_ticket(self.alice, self.singles, heartbeat_at, heartbeat_at)
        self.get_status()
        self.assert_ticket(self.alice, self.singles, heartbeat_at, heartbeat_at)

    def test_match_found(self):
        match = make_match(self.singles, [[self.bob], [self.alice]])
        self.assert_status(
            self.get_status(),
            {"status": "match_found", "ticket": None, "current_match_id": match.pk},
        )

    def test_newest_match(self):
        make_match(self.singles, [[self.alice], [self.bob]], created_at=self.now)
        newer = make_match(
            self.blitz, [[self.alice], [self.bob]], created_at=self.now + timedelta(seconds=1)
        )
        self.assertEqual(self.get_status().json()["current_match_id"], newer.pk)

    def test_concluded_match(self):
        make_match(self.singles, [[self.alice], [self.bob]], scores=[1, 0], concluded=True)
        self.assert_status(self.get_status(), NOT_SEARCHING)

    def test_other_players_match(self):
        carol = make_user("carol")
        make_match(self.singles, [[self.bob], [carol]])
        self.make_ticket(carol, self.singles, self.now, self.now)
        self.make_ticket(self.bob, self.blitz, self.now, self.now)
        self.assert_status(self.get_status(), NOT_SEARCHING)

    def test_searching_during_a_match(self):
        # Searching takes precedence, and the match is still linked
        match = make_match(self.singles, [[self.alice], [self.bob]])
        self.make_ticket(self.alice, self.blitz, self.now, self.now)
        self.assert_status(
            self.get_status(),
            self.searching(
                self.blitz, self.now, self.now, waited_seconds=0, current_match_id=match.pk
            ),
        )

    def test_query_budget(self):
        make_match(self.singles, [[self.alice], [self.bob]])
        make_match(self.doubles, [[self.alice, self.bob], [make_user("c"), make_user("d")]])
        self.make_ticket(self.alice, self.blitz, self.now, self.now)
        with self.assert_queries(2):
            response = self.get_status()
        self.assertEqual(response.json()["status"], "searching")

    def test_anonymous(self):
        response = self.get_status(client=csrf_client())
        self.assertEqual(response.status_code, HTTPStatus.UNAUTHORIZED)
        self.assertEqual(response.json(), UNAUTHORIZED)


class JoinTests(QueueingTestCase):
    def test_join(self):
        self.assert_status(
            self.join(self.singles.pk),
            self.searching(self.singles, self.now, self.now, waited_seconds=0),
        )
        self.assert_ticket(self.alice, self.singles, self.now, self.now)
        rating = Rating.objects.get(user=self.alice)
        self.assertEqual(
            (rating.game, rating.mu, rating.sigma), (self.tennis, DEFAULT_MU, DEFAULT_SIGMA)
        )

    def test_double_join_creates_one_rating(self):
        self.assertEqual(self.join(self.singles.pk).status_code, HTTPStatus.OK)
        self.assertEqual(self.join(self.singles.pk).status_code, HTTPStatus.OK)
        self.assertEqual(Rating.objects.filter(user=self.alice, game=self.tennis).count(), 1)

    def test_keeps_my_rating(self):
        Rating.objects.create(user=self.alice, game=self.tennis, mu=30.0, sigma=3.0)
        self.join(self.doubles.pk)
        rating = Rating.objects.get(user=self.alice)
        self.assertEqual((rating.mu, rating.sigma), (30.0, 3.0))

    def test_rejoin_keeps_queued_at(self):
        # Retries and double clicks don't cost the wait
        self.join(self.singles.pk)
        later = self.now + timedelta(seconds=20)
        self.assert_status(
            self.join(self.singles.pk, at=later),
            self.searching(self.singles, self.now, later, waited_seconds=20),
        )
        self.assert_ticket(self.alice, self.singles, self.now, later)

    def test_rejoin_at_the_last_moment(self):
        # The ticket is still active exactly KEEP_ALIVE_TIME after its last heartbeat
        queued_at = self.now - KEEP_ALIVE_TIME
        self.make_ticket(self.alice, self.singles, queued_at, queued_at)
        self.assert_status(
            self.join(self.singles.pk),
            self.searching(self.singles, queued_at, self.now, waited_seconds=30),
        )

    def test_switch_queue(self):
        self.join(self.singles.pk)
        for queue in (self.doubles, self.blitz):
            with self.subTest(queue=queue):
                later = self.now + timedelta(seconds=20)
                self.assert_status(
                    self.join(queue.pk, at=later),
                    self.searching(queue, later, later, waited_seconds=0),
                )
                self.assert_ticket(self.alice, queue, later, later)
        self.assertEqual(
            set(Rating.objects.filter(user=self.alice).values_list("game", flat=True)),
            {self.tennis.pk, self.chess.pk},
        )

    def test_resume_paused_ticket(self):
        # Resuming restarts the wait, so a search abandoned long ago gets no priority
        queued_at = self.now - timedelta(minutes=10)
        self.make_ticket(self.alice, self.singles, queued_at, self.now - timedelta(seconds=31))
        self.assert_status(
            self.join(self.singles.pk),
            self.searching(self.singles, self.now, self.now, waited_seconds=0),
        )
        self.assert_ticket(self.alice, self.singles, self.now, self.now)

    def test_join_during_a_match(self):
        match = make_match(self.singles, [[self.alice], [self.bob]])
        self.assert_status(
            self.join(self.singles.pk),
            self.searching(
                self.singles, self.now, self.now, waited_seconds=0, current_match_id=match.pk
            ),
        )

    def test_other_players_tickets(self):
        queued_at = self.now - timedelta(seconds=10)
        self.make_ticket(self.bob, self.singles, queued_at, queued_at)
        self.join(self.singles.pk)
        self.assert_ticket(self.bob, self.singles, queued_at, queued_at)

    def test_unknown_queue(self):
        queued_at = self.now - timedelta(seconds=10)
        self.make_ticket(self.alice, self.singles, queued_at, queued_at)
        # Including an id too large for the database's integers
        for queue_id in (999, 0, -1, 2**63, 10**30):
            with self.subTest(queue_id=queue_id):
                response = self.join(queue_id)
                self.assertEqual(response.status_code, HTTPStatus.UNPROCESSABLE_CONTENT)
                self.assertEqual(
                    response.json(),
                    {
                        "code": "validation_error",
                        "detail": "Invalid input",
                        "errors": [
                            {
                                "loc": ["body", "payload", "queue_id"],
                                "msg": "Queue not found",
                                "type": "does_not_exist",
                            }
                        ],
                    },
                )
        self.assert_ticket(self.alice, self.singles, queued_at, queued_at)
        self.assertFalse(Rating.objects.filter(user=self.alice).exists())

    def test_invalid_body(self):
        for body, loc, error_type in [
            (None, ["body", "payload"], "missing"),
            ({}, ["body", "payload", "queue_id"], "missing"),
            ({"queue_id": "singles"}, ["body", "payload", "queue_id"], "int_parsing"),
            ({"queue_id": None}, ["body", "payload", "queue_id"], "int_type"),
        ]:
            with self.subTest(body=body), self.at(self.now):
                if body is None:
                    response = self.client.put(TICKET_URL)
                else:
                    response = self.client.put(TICKET_URL, body, content_type="application/json")
                self.assertEqual(response.status_code, HTTPStatus.UNPROCESSABLE_CONTENT)
                body = response.json()
                self.assertEqual(body["code"], "validation_error")
                [error] = body["errors"]
                self.assertEqual((error["loc"], error["type"]), (loc, error_type))
        self.assertFalse(Ticket.objects.exists())

    def test_rolls_back_on_error(self):
        # The ticket and the rating are written together, or not at all
        queued_at = self.now - timedelta(minutes=10)
        self.make_ticket(self.alice, self.singles, queued_at, queued_at)
        with (
            mock.patch.object(Rating.objects, "get_or_create", side_effect=DatabaseError),
            self.assertRaises(DatabaseError),
        ):
            self.join(self.blitz.pk)
        self.assert_ticket(self.alice, self.singles, queued_at, queued_at)

        Ticket.objects.all().delete()
        with (
            mock.patch.object(Rating.objects, "get_or_create", side_effect=DatabaseError),
            self.assertRaises(DatabaseError),
        ):
            self.join(self.blitz.pk)
        self.assertFalse(Ticket.objects.exists())

    def test_csrf(self):
        for queue_id in (self.singles.pk, 999):
            with self.subTest(queue_id=queue_id):
                response = self.join(queue_id, x_csrftoken="")
                self.assertEqual(response.status_code, HTTPStatus.FORBIDDEN)
                self.assertEqual(response.json(), CSRF_FAILED)
        self.assertFalse(Ticket.objects.exists())
        self.assertFalse(Rating.objects.exists())

    def test_anonymous(self):
        for queue_id in (self.singles.pk, 999):
            with self.subTest(queue_id=queue_id):
                response = self.join(queue_id, client=csrf_client())
                self.assertEqual(response.status_code, HTTPStatus.UNAUTHORIZED)
                self.assertEqual(response.json(), UNAUTHORIZED)
        self.assertFalse(Ticket.objects.exists())


class LeaveTests(QueueingTestCase):
    def test_leave(self):
        self.join(self.singles.pk)
        self.assert_status(self.leave(), NOT_SEARCHING)
        self.assertFalse(Ticket.objects.exists())

    def test_leave_paused_ticket(self):
        long_ago = self.now - timedelta(days=2)
        self.make_ticket(self.alice, self.singles, long_ago, long_ago)
        self.assert_status(self.leave(), NOT_SEARCHING)
        self.assertFalse(Ticket.objects.exists())

    def test_not_searching(self):
        self.assert_status(self.leave(), NOT_SEARCHING)
        self.assert_status(self.leave(), NOT_SEARCHING)

    def test_after_a_match(self):
        # The matchmaker has already replaced the ticket with a match
        match = make_match(self.singles, [[self.alice], [self.bob]])
        self.assert_status(
            self.leave(), {"status": "match_found", "ticket": None, "current_match_id": match.pk}
        )

    def test_other_players_tickets(self):
        self.make_ticket(self.bob, self.singles, self.now, self.now)
        self.join(self.singles.pk)
        self.leave()
        self.assert_ticket(self.bob, self.singles, self.now, self.now)

    def test_csrf(self):
        self.join(self.singles.pk)
        response = self.leave(x_csrftoken="")
        self.assertEqual(response.status_code, HTTPStatus.FORBIDDEN)
        self.assertEqual(response.json(), CSRF_FAILED)
        self.assertTrue(Ticket.objects.filter(user=self.alice).exists())

    def test_anonymous(self):
        response = self.leave(client=csrf_client())
        self.assertEqual(response.status_code, HTTPStatus.UNAUTHORIZED)
        self.assertEqual(response.json(), UNAUTHORIZED)


class HeartbeatTests(QueueingTestCase):
    def test_refreshes_active_ticket(self):
        queued_at = self.now - timedelta(seconds=40)
        self.make_ticket(self.alice, self.doubles, queued_at, self.now - timedelta(seconds=2))
        self.assert_status(
            self.heartbeat(),
            self.searching(self.doubles, queued_at, self.now, waited_seconds=40),
        )
        self.assert_ticket(self.alice, self.doubles, queued_at, self.now)

    def test_keeps_ticket_active(self):
        self.join(self.singles.pk)
        for seconds in range(25, 200, 25):
            self.heartbeat(at=self.now + timedelta(seconds=seconds))
        later = self.now + timedelta(seconds=200)
        ticket = self.get_status(at=later).json()["ticket"]
        self.assertIs(ticket["is_active"], True)
        self.assertEqual(ticket["waited_seconds"], 200)

    def test_last_moment(self):
        # The ticket is still active exactly KEEP_ALIVE_TIME after its last heartbeat
        queued_at = self.now - KEEP_ALIVE_TIME
        self.make_ticket(self.alice, self.singles, queued_at, queued_at)
        self.assert_status(
            self.heartbeat(),
            self.searching(self.singles, queued_at, self.now, waited_seconds=30),
        )
        self.assert_ticket(self.alice, self.singles, queued_at, self.now)

    def test_paused_ticket(self):
        # Coming back after an absence doesn't resume the search: the user does
        queued_at = self.now - timedelta(minutes=10)
        heartbeat_at = self.now - timedelta(seconds=30, microseconds=1)
        self.make_ticket(self.alice, self.singles, queued_at, heartbeat_at)
        self.assert_status(
            self.heartbeat(),
            self.searching(
                self.singles, queued_at, heartbeat_at, waited_seconds=600, is_active=False
            ),
        )
        self.assert_ticket(self.alice, self.singles, queued_at, heartbeat_at)

    def test_never_creates_a_ticket(self):
        self.assert_status(self.heartbeat(), NOT_SEARCHING)
        self.join(self.singles.pk)
        self.leave()
        self.assert_status(self.heartbeat(), NOT_SEARCHING)
        self.assertFalse(Ticket.objects.exists())

    def test_after_a_match(self):
        # How a searching client finds out about its match
        self.join(self.singles.pk)
        Ticket.objects.all().delete()
        match = make_match(self.singles, [[self.alice], [self.bob]])
        self.assert_status(
            self.heartbeat(),
            {"status": "match_found", "ticket": None, "current_match_id": match.pk},
        )
        self.assertFalse(Ticket.objects.exists())

    def test_other_players_tickets(self):
        heartbeat_at = self.now - timedelta(seconds=10)
        self.make_ticket(self.bob, self.singles, heartbeat_at, heartbeat_at)
        self.join(self.singles.pk)
        self.heartbeat()
        self.assert_ticket(self.bob, self.singles, heartbeat_at, heartbeat_at)

    def test_csrf(self):
        heartbeat_at = self.now - timedelta(seconds=10)
        self.make_ticket(self.alice, self.singles, heartbeat_at, heartbeat_at)
        response = self.heartbeat(x_csrftoken="")
        self.assertEqual(response.status_code, HTTPStatus.FORBIDDEN)
        self.assertEqual(response.json(), CSRF_FAILED)
        self.assert_ticket(self.alice, self.singles, heartbeat_at, heartbeat_at)

    def test_anonymous(self):
        response = self.heartbeat(client=csrf_client())
        self.assertEqual(response.status_code, HTTPStatus.UNAUTHORIZED)
        self.assertEqual(response.json(), UNAUTHORIZED)


class QueueingOpenApiTests(TestCase):
    def setUp(self):
        self.schema = api.get_openapi_schema()

    def test_paths(self):
        paths = self.schema["paths"]
        expected = {
            (STATUS_URL, "get"): {200, 401},
            (TICKET_URL, "put"): {200, 401, 403, 422},
            (TICKET_URL, "delete"): {200, 401, 403},
            (HEARTBEAT_URL, "post"): {200, 401, 403},
        }
        self.assertEqual(list(paths[STATUS_URL]), ["get"])
        self.assertEqual(list(paths[TICKET_URL]), ["put", "delete"])
        self.assertEqual(list(paths[HEARTBEAT_URL]), ["post"])
        for (url, method), statuses in expected.items():
            with self.subTest(url=url, method=method):
                operation = paths[url][method]
                self.assertEqual(set(operation["responses"]), statuses)
                self.assertEqual(
                    operation["responses"][200]["content"]["application/json"]["schema"],
                    {"$ref": "#/components/schemas/MatchmakingStatusOut"},
                )
                self.assertEqual(operation["tags"], ["matchmaking"])
                self.assertEqual(operation["security"], [{"SessionAuth": []}])

        self.assertEqual(
            paths[TICKET_URL]["put"]["requestBody"]["content"]["application/json"]["schema"],
            {"$ref": "#/components/schemas/TicketIn"},
        )

    def test_schemas(self):
        schemas = self.schema["components"]["schemas"]
        self.assertEqual(
            schemas["MatchmakingStatus"]["enum"], ["not_searching", "searching", "match_found"]
        )
        # Every field is always present, even when it is null
        for name, fields in {
            "MatchmakingStatusOut": ["status", "ticket", "current_match_id"],
            "TicketOut": ["queue", "queued_at", "waited_seconds", "last_heartbeat_at", "is_active"],
            "TicketIn": ["queue_id"],
        }.items():
            with self.subTest(schema=name):
                self.assertEqual(list(schemas[name]["properties"]), fields)
                self.assertEqual(schemas[name]["required"], fields)
