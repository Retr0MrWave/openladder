import re
from datetime import timedelta
from http import HTTPStatus
from unittest import skipUnless

from django.contrib.auth import get_user_model, login
from django.core.exceptions import PermissionDenied
from django.db import IntegrityError, connection, transaction
from django.http import Http404
from django.test import Client, TestCase, override_settings
from django.urls import path
from django.utils import timezone
from django.views.decorators.csrf import csrf_exempt
from ninja import NinjaAPI, Query, Schema
from ninja.errors import HttpError, ValidationError

from matchmaking.api import api
from matchmaking.api.common import (
    current_match,
    game_ref,
    match_status,
    paginate,
    queue_ref,
    team_sizes,
    user_ref,
)
from matchmaking.api.errors import (
    ApiError,
    ErrorCode,
    ErrorOut,
    error_responses,
    field_error,
    install_error_handlers,
)
from matchmaking.api.schemas import GameRefOut, MatchStatus, PageMeta, PageQuery, QueueRefOut
from matchmaking.api.security import csrf_auth
from matchmaking.api.testing import CSRF_TOKEN, csrf_client, make_match, make_queue, make_user
from matchmaking.models import Game, Rating, Score
from matchmaking.ratings import DEFAULT_MU, DEFAULT_SIGMA

User = get_user_model()

CSRF_FAILED = {
    "code": "csrf_failed",
    "detail": "CSRF check failed. Fetch /api/v1/auth/csrf and retry.",
}

# An API set up like the real one, with endpoints that fail in different ways
example_api = NinjaAPI(auth=api.auth, urls_namespace="example-api")
install_error_handlers(example_api)


class QueueIn(Schema):
    queue_id: int


class LoginIn(Schema):
    username: str


class ExampleGamePageOut(PageMeta):
    items: list[GameRefOut]


@example_api.post("/join")
def join(request, payload: QueueIn):
    return {"queue_id": payload.queue_id}


@example_api.post("/public", auth=csrf_auth)
def public(request):
    return {"username": request.user.get_username()}


@example_api.post("/login", auth=csrf_auth)
def log_in(request, payload: LoginIn):
    # Rotates the CSRF token, like the real login and register endpoints
    login(request, User.objects.get(username=payload.username))
    return {"ok": True}


@example_api.post("/exempt")
@csrf_exempt
def exempt(request):
    return {"ok": True}


@example_api.get("/missing")
def missing(request):
    raise Http404("No Match matches the given query.")


@example_api.get("/forbidden")
def forbidden(request):
    raise PermissionDenied


@example_api.get("/conflict")
def conflict(request):
    raise ApiError(HTTPStatus.CONFLICT, ErrorCode.match_concluded, "The match has concluded.")


@example_api.get("/http-error/{status}")
def http_error(request, status: int):
    raise HttpError(status, "Something went wrong")


@example_api.get("/field-error")
def raise_field_error(request):
    raise ValidationError([field_error(["body", "payload", "queue_id"], "No such queue")])


@example_api.get("/games", response=ExampleGamePageOut)
def list_games(request, query: Query[PageQuery]):
    page = paginate(Game.objects.order_by("game_id"), query)
    page["items"] = [game_ref(game) for game in page["items"]]
    return page


urlpatterns = [path("api/", example_api.urls)]


@override_settings(ROOT_URLCONF=__name__)
class ErrorResponseTests(TestCase):
    def setUp(self):
        self.client.force_login(make_user("testuser"))

    def test_validation_error(self):
        response = self.client.post("/api/join", {}, content_type="application/json")
        self.assertEqual(response.status_code, HTTPStatus.UNPROCESSABLE_CONTENT)
        self.assertEqual(
            response.json(),
            {
                "code": "validation_error",
                "detail": "Invalid input",
                "errors": [
                    {
                        "loc": ["body", "payload", "queue_id"],
                        "msg": "Field required",
                        "type": "missing",
                    }
                ],
            },
        )

    def test_field_error(self):
        response = self.client.get("/api/field-error")
        self.assertEqual(response.status_code, HTTPStatus.UNPROCESSABLE_CONTENT)
        self.assertEqual(
            response.json(),
            {
                "code": "validation_error",
                "detail": "Invalid input",
                "errors": [
                    {
                        "loc": ["body", "payload", "queue_id"],
                        "msg": "No such queue",
                        "type": "invalid",
                    }
                ],
            },
        )

    def test_invalid_json(self):
        response = self.client.post("/api/join", "{", content_type="application/json")
        self.assertEqual(response.status_code, HTTPStatus.BAD_REQUEST)
        self.assertEqual(
            response.json(), {"code": "bad_request", "detail": "Cannot parse request body"}
        )

    def test_not_found_hides_message(self):
        response = self.client.get("/api/missing")
        self.assertEqual(response.status_code, HTTPStatus.NOT_FOUND)
        self.assertEqual(response.json(), {"code": "not_found", "detail": "Not Found"})

    def test_permission_denied(self):
        response = self.client.get("/api/forbidden")
        self.assertEqual(response.status_code, HTTPStatus.FORBIDDEN)
        self.assertEqual(response.json(), {"code": "forbidden", "detail": "Forbidden"})

    def test_api_error(self):
        response = self.client.get("/api/conflict")
        self.assertEqual(response.status_code, HTTPStatus.CONFLICT)
        self.assertEqual(
            response.json(), {"code": "match_concluded", "detail": "The match has concluded."}
        )

    def test_derived_codes_are_error_codes(self):
        expected = {
            HTTPStatus.BAD_REQUEST: ErrorCode.bad_request,
            HTTPStatus.UNAUTHORIZED: ErrorCode.unauthorized,
            HTTPStatus.FORBIDDEN: ErrorCode.forbidden,
            HTTPStatus.NOT_FOUND: ErrorCode.not_found,
        }
        for status, code in expected.items():
            with self.subTest(status=status):
                response = self.client.get(f"/api/http-error/{status.value}")
                self.assertEqual(response.status_code, status)
                self.assertEqual(response.json()["code"], code)

    def test_status_without_error_code(self):
        # A plain HttpError(409) would send "conflict", which clients don't know
        with self.assertRaisesMessage(ValueError, "'conflict' isn't an ErrorCode"):
            self.client.get("/api/http-error/409")

    def test_error_responses(self):
        self.assertEqual(error_responses(401, 404), {401: ErrorOut, 404: ErrorOut})


@override_settings(ROOT_URLCONF=__name__)
class CsrfTests(TestCase):
    def setUp(self):
        self.user = make_user("testuser")

    def post(self, client, url, **headers):
        return client.post(url, {"queue_id": 1}, content_type="application/json", headers=headers)

    def test_unsafe_method_without_token(self):
        response = self.post(csrf_client(self.user), "/api/join", x_csrftoken="")
        self.assertEqual(response.status_code, HTTPStatus.FORBIDDEN)
        self.assertEqual(response.json(), CSRF_FAILED)

    def test_unsafe_method_with_wrong_token(self):
        response = self.post(csrf_client(self.user), "/api/join", x_csrftoken="b" * 32)
        self.assertEqual(response.status_code, HTTPStatus.FORBIDDEN)
        self.assertEqual(response.json(), CSRF_FAILED)

    def test_unsafe_method_with_token(self):
        response = self.post(csrf_client(self.user), "/api/join")
        self.assertEqual(response.status_code, HTTPStatus.OK)
        self.assertEqual(response.json(), {"queue_id": 1})

    def test_form_encoded_body(self):
        # The CSRF check reads request.POST, which must leave the body readable
        # for the endpoint's JSON parser
        response = csrf_client(self.user).post("/api/join", {"queue_id": 1})
        self.assertEqual(response.status_code, HTTPStatus.BAD_REQUEST)
        self.assertEqual(response.json()["code"], "bad_request")

    def test_safe_method_without_token(self):
        response = csrf_client(self.user).get("/api/conflict", headers={"X-CSRFToken": ""})
        self.assertEqual(response.status_code, HTTPStatus.CONFLICT)

    def test_anonymous_gets_unauthorized_before_csrf_check(self):
        for token in ("", CSRF_TOKEN):
            with self.subTest(token=token):
                response = self.post(csrf_client(), "/api/join", x_csrftoken=token)
                self.assertEqual(response.status_code, HTTPStatus.UNAUTHORIZED)
                self.assertEqual(
                    response.json(), {"code": "unauthorized", "detail": "Unauthorized"}
                )

    def test_csrf_auth_rejects_missing_token(self):
        for user in (None, self.user):
            with self.subTest(user=user):
                response = self.post(csrf_client(user), "/api/public", x_csrftoken="")
                self.assertEqual(response.status_code, HTTPStatus.FORBIDDEN)
                self.assertEqual(response.json(), CSRF_FAILED)

    def test_csrf_auth_accepts_valid_token(self):
        response = self.post(csrf_client(), "/api/public")
        self.assertEqual(response.status_code, HTTPStatus.OK)
        self.assertEqual(response.json(), {"username": ""})

        response = self.post(csrf_client(self.user), "/api/public")
        self.assertEqual(response.status_code, HTTPStatus.OK)
        self.assertEqual(response.json(), {"username": "testuser"})

    def test_csrf_exempt_operation(self):
        response = self.post(csrf_client(self.user), "/api/exempt", x_csrftoken="")
        self.assertEqual(response.status_code, HTTPStatus.OK)

    def test_client_sends_the_rotated_token(self):
        # Logging in rotates the token, and the client sends the new one
        client = csrf_client()
        response = client.post(
            "/api/login", {"username": "testuser"}, content_type="application/json"
        )
        self.assertEqual(response.status_code, HTTPStatus.OK)
        self.assertNotEqual(client.cookies["csrftoken"].value, CSRF_TOKEN)

        response = self.post(client, "/api/join")
        self.assertEqual(response.status_code, HTTPStatus.OK)
        response = self.post(client, "/api/join", x_csrftoken=CSRF_TOKEN)
        self.assertEqual(response.json(), CSRF_FAILED)

    def test_docs_send_the_csrf_token(self):
        # Ninja's docs only send it if the API's default auth has `csrf` set
        client = Client(enforce_csrf_checks=True)
        client.force_login(self.user)
        response = client.get("/api/docs")
        self.assertContains(response, 'data-api-csrf="true"')
        [token] = re.findall(r'data-csrf-token="([^"]+)"', response.text)

        response = self.post(client, "/api/join", x_csrftoken=token)
        self.assertEqual(response.status_code, HTTPStatus.OK)


def unprotected_unsafe_operations(schema: dict) -> list[str]:
    """Operations with an unsafe method that the OpenAPI schema lists without security."""
    return [
        f"{method.upper()} {url}"
        for url, operations in schema["paths"].items()
        for method, operation in operations.items()
        if method.upper() not in {"GET", "HEAD", "OPTIONS"} and not operation.get("security")
    ]


class OpenApiSchemaTests(TestCase):
    def setUp(self):
        self.schema = api.get_openapi_schema()

    def test_schema(self):
        self.assertIn("/api/v1/me", self.schema["paths"])
        self.assertIn("ErrorOut", self.schema["components"]["schemas"])

    def test_session_auth_is_the_default(self):
        operation = self.schema["paths"]["/api/v1/me"]["get"]
        self.assertEqual(operation["security"], [{"SessionAuth": []}])
        self.assertEqual(
            self.schema["components"]["securitySchemes"]["SessionAuth"],
            {"type": "apiKey", "in": "cookie", "name": "sessionid"},
        )

    def test_unsafe_operations_have_security(self):
        self.assertEqual(unprotected_unsafe_operations(self.schema), [])

    def test_unprotected_unsafe_operations_are_found(self):
        unprotected_api = NinjaAPI(auth=api.auth, urls_namespace="unprotected-api")

        @unprotected_api.post("/protected")
        def protected(request):
            pass

        @unprotected_api.post("/public", auth=csrf_auth)
        def public(request):
            pass

        @unprotected_api.delete("/unprotected", auth=None)
        def unprotected(request):
            pass

        @unprotected_api.get("/unprotected-get", auth=None)
        def unprotected_get(request):
            pass

        # Not mounted in any URLconf, so give the path prefix
        schema = unprotected_api.get_openapi_schema(path_prefix="")
        self.assertEqual(unprotected_unsafe_operations(schema), ["DELETE /unprotected"])
        self.assertEqual(schema["paths"]["/public"]["post"]["security"], [{"CsrfAuth": []}])
        self.assertEqual(
            schema["components"]["securitySchemes"]["CsrfAuth"],
            {"type": "apiKey", "in": "header", "name": "X-CSRFToken"},
        )

    def test_error_code_component(self):
        schemas = self.schema["components"]["schemas"]
        self.assertEqual(schemas["ErrorCode"]["enum"], [code.value for code in ErrorCode])
        self.assertEqual(
            schemas["ErrorOut"]["properties"]["code"], {"$ref": "#/components/schemas/ErrorCode"}
        )


@override_settings(ROOT_URLCONF=__name__)
class PaginateTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.games = [Game.objects.create(game_name=f"Game {i}") for i in range(5)]

    def page(self, page, page_size, queryset=None):
        queryset = Game.objects.order_by("game_id") if queryset is None else queryset
        return paginate(queryset, PageQuery(page=page, page_size=page_size))

    def test_pages(self):
        self.assertEqual(
            self.page(1, 2),
            {"items": self.games[:2], "count": 5, "page": 1, "page_size": 2, "num_pages": 3},
        )
        self.assertEqual(self.page(3, 2)["items"], self.games[4:])

    def test_page_past_the_end(self):
        self.assertEqual(
            self.page(4, 2),
            {"items": [], "count": 5, "page": 4, "page_size": 2, "num_pages": 3},
        )

    def test_no_items(self):
        self.assertEqual(
            self.page(1, 20, Game.objects.none()),
            {"items": [], "count": 0, "page": 1, "page_size": 20, "num_pages": 1},
        )

    def test_huge_page_only_counts(self):
        with self.assertNumQueries(1):
            page = self.page(10**20, 20)
        self.assertEqual(page["items"], [])
        self.assertEqual(page["count"], 5)

    def test_page_query(self):
        self.client.force_login(make_user("testuser"))
        response = self.client.get("/api/games")
        self.assertEqual(response.status_code, HTTPStatus.OK)
        self.assertEqual(
            response.json(),
            {
                "items": [game_ref(game) for game in self.games],
                "count": 5,
                "page": 1,
                "page_size": 20,
                "num_pages": 1,
            },
        )

        response = self.client.get("/api/games", {"page": 10**20, "page_size": 100})
        self.assertEqual(response.status_code, HTTPStatus.OK)
        self.assertEqual(response.json()["items"], [])

        for params, loc, error_type in [
            ({"page": 0}, ["query", "page"], "greater_than_equal"),
            ({"page_size": 0}, ["query", "page_size"], "greater_than_equal"),
            ({"page_size": 101}, ["query", "page_size"], "less_than_equal"),
            ({"page": "x"}, ["query", "page"], "int_parsing"),
        ]:
            with self.subTest(params=params):
                response = self.client.get("/api/games", params)
                self.assertEqual(response.status_code, HTTPStatus.UNPROCESSABLE_CONTENT)
                [error] = response.json()["errors"]
                self.assertEqual((error["loc"], error["type"]), (loc, error_type))


class CommonTests(TestCase):
    def test_team_sizes(self):
        self.assertEqual(team_sizes("1,1"), [1, 1])
        self.assertEqual(team_sizes("1,2"), [1, 2])
        self.assertEqual(team_sizes("1,1,1"), [1, 1, 1])

    def test_refs(self):
        user = make_user("alice")
        queue = make_queue("Tennis", "Doubles", "2,2")
        self.assertEqual(user_ref(user), {"id": user.pk, "username": "alice"})
        self.assertEqual(
            queue_ref(queue),
            {
                "id": queue.pk,
                "name": "Doubles",
                "game": {"id": queue.game.pk, "name": "Tennis"},
            },
        )
        QueueRefOut.model_validate(queue_ref(queue))

    def test_match_status(self):
        self.assertEqual(match_status(False, False), MatchStatus.awaiting_scores)
        self.assertEqual(match_status(False, True), MatchStatus.awaiting_confirmation)
        self.assertEqual(match_status(True, True), MatchStatus.concluded)
        self.assertEqual(match_status(True, False), MatchStatus.concluded)

    def test_current_match(self):
        alice, bob, carol = make_user("alice"), make_user("bob"), make_user("carol")
        queue = make_queue()
        self.assertIsNone(current_match(alice))

        now = timezone.now()
        older = make_match(queue, [[alice], [bob]], created_at=now - timedelta(minutes=5))
        newer = make_match(queue, [[carol], [alice]], created_at=now)
        make_match(queue, [[alice], [bob]], concluded=True, created_at=now + timedelta(minutes=1))
        bobs_newest = make_match(queue, [[bob], [carol]], created_at=now + timedelta(minutes=2))

        with self.assertNumQueries(1):
            match = current_match(alice)
            self.assertEqual(match.queue.game.game_name, "Tennis")
        self.assertEqual(match, newer)
        self.assertEqual(current_match(bob), bobs_newest)
        self.assertNotEqual(current_match(bob), older)

        # Matches created at the same time: the later one
        same_time = make_match(queue, [[alice], [carol]], created_at=now)
        self.assertEqual(current_match(alice), same_time)


class TestingHelperTests(TestCase):
    def test_make_user(self):
        user = make_user("alice")
        self.assertTrue(self.client.login(username="alice", password="Test-password-1"))
        self.assertNotEqual(make_user("bob").password, "Test-password-1")
        self.assertTrue(user.is_active)

    def test_make_match(self):
        alice, bob, carol = make_user("alice"), make_user("bob"), make_user("carol")
        queue = make_queue("TestGame", "1v2", "1,2")
        Rating.objects.create(user=alice, game=queue.game, mu=30.0, sigma=5.0)
        created_at = timezone.now() - timedelta(hours=1)

        match = make_match(
            queue,
            [[alice], [bob, carol]],
            scores=[3, 2],
            confirmed={alice, bob, carol},
            concluded=True,
            rating_changes={alice: (31.0, 4.5), bob: (24.0, 8.0)},
            created_at=created_at,
        )

        match.refresh_from_db()
        self.assertTrue(match.has_concluded)
        self.assertEqual((match.timestamp, match.concluded_at), (created_at, created_at))
        rows = Score.objects.filter(match=match).order_by("score_id")
        self.assertEqual(
            [
                (s.user, s.team, s.team_name, s.score, s.score_confirmed, s.rating_after)
                for s in rows
            ],
            [
                (alice, 0, "Team of alice", 3, True, 31.0),
                (bob, 1, "Team of bob", 2, True, 24.0),
                (carol, 1, "Team of bob", 2, True, None),
            ],
        )
        alice_score = rows[0]
        self.assertEqual(
            (alice_score.rating_delta, alice_score.sigma_before, alice_score.sigma_after),
            (1.0, 5.0, 4.5),
        )
        self.assertEqual(
            {(r.user, r.mu, r.sigma) for r in Rating.objects.filter(game=queue.game)},
            {(alice, 31.0, 4.5), (bob, 24.0, 8.0), (carol, DEFAULT_MU, DEFAULT_SIGMA)},
        )

    def test_make_match_defaults(self):
        alice, bob = make_user("alice"), make_user("bob")
        match = make_match(make_queue(), [[alice], [bob]])
        self.assertFalse(match.has_concluded)
        self.assertIsNone(match.concluded_at)
        self.assertEqual(
            list(Score.objects.filter(match=match).values_list("score", "score_confirmed")),
            [(None, False), (None, False)],
        )

    def test_make_match_rejects_inconsistent_arguments(self):
        alice, bob = make_user("alice"), make_user("bob")
        queue = make_queue()
        with self.assertRaises(ValueError):
            make_match(queue, [[alice], [bob]], scores=[1])
        with self.assertRaises(ValueError):
            make_match(queue, [[alice], [bob]], rating_changes={alice: (26.0, 8.0)})


class ConstraintTests(TestCase):
    def test_one_rating_per_user_and_game(self):
        user = make_user("alice")
        queue = make_queue()
        Rating.objects.create(user=user, game=queue.game, mu=DEFAULT_MU, sigma=DEFAULT_SIGMA)
        with self.assertRaises(IntegrityError), transaction.atomic():
            Rating.objects.create(user=user, game=queue.game, mu=DEFAULT_MU, sigma=DEFAULT_SIGMA)

        other_game = make_queue("Chess").game
        Rating.objects.create(user=user, game=other_game, mu=DEFAULT_MU, sigma=DEFAULT_SIGMA)

    def test_one_score_per_match_and_user(self):
        alice, bob = make_user("alice"), make_user("bob")
        match = make_match(make_queue(), [[alice], [bob]])
        with self.assertRaises(IntegrityError), transaction.atomic():
            Score.objects.create(match=match, user=alice, team=1)


class DatabaseSettingsTests(TestCase):
    @skipUnless(connection.vendor == "sqlite", "SQLite only")
    def test_sqlite_transactions_take_the_write_lock(self):
        self.assertEqual(connection.settings_dict["OPTIONS"]["transaction_mode"], "IMMEDIATE")
