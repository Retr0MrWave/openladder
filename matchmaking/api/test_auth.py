from collections.abc import Iterator
from contextlib import contextmanager
from http import HTTPStatus
from unittest import mock

from django.contrib.auth import get_user_model
from django.contrib.auth.forms import UserCreationForm
from django.contrib.auth.hashers import PBKDF2PasswordHasher
from django.core.exceptions import ValidationError
from django.db import IntegrityError, connection
from django.test import TestCase

from matchmaking.api import api
from matchmaking.api.testing import CSRF_TOKEN, CsrfClient, csrf_client, make_queue, make_user
from matchmaking.models import Ticket
from matchmaking.validators import CustomPasswordValidator

User = get_user_model()

UNAUTHORIZED = {"code": "unauthorized", "detail": "Unauthorized"}
CSRF_FAILED = {
    "code": "csrf_failed",
    "detail": "CSRF check failed. Fetch /api/v1/auth/csrf and retry.",
}
INVALID_CREDENTIALS = {
    "code": "invalid_credentials",
    "detail": "Your username and password didn't match.",
}

# The session and the user, which the middleware loads for every request. Query
# budgets don't count them.
MIDDLEWARE_QUERIES = 2

CSRF_URL = "/api/v1/auth/csrf"
LOGIN_URL = "/api/v1/auth/login"
LOGOUT_URL = "/api/v1/auth/logout"
REGISTER_URL = "/api/v1/auth/register"
ME_URL = "/api/v1/me"

PASSWORD = "Test-password-1"
USERNAME_LOC = ["body", "payload", "username"]
PASSWORD_LOC = ["body", "payload", "password"]


def validation_error(*errors: tuple[list, str, str]) -> dict:
    """A 422 response body with these `(loc, msg, type)` errors."""
    return {
        "code": "validation_error",
        "detail": "Invalid input",
        "errors": [{"loc": loc, "msg": msg, "type": type} for loc, msg, type in errors],
    }


class AuthTestCase(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.alice = make_user("alice", PASSWORD)
        cls.bob = make_user("bob", PASSWORD)
        # What login and GET /me return for alice
        cls.alice_out = {"id": cls.alice.pk, "username": "alice", "is_staff": False}

    def setUp(self):
        # Not logged in, with a valid CSRF token
        self.client = csrf_client()

    def post(self, url: str, payload: dict | None = None, client=None, **headers):
        client = client or self.client
        if payload is None:
            return client.generic("POST", url, headers=headers)  # no body at all
        return client.post(url, payload, content_type="application/json", headers=headers)

    def log_in(self, username: str, password: str = PASSWORD, client=None, **headers):
        return self.post(LOGIN_URL, {"username": username, "password": password}, client, **headers)

    def register(self, username: str, password: str, client=None, **headers):
        return self.post(
            REGISTER_URL, {"username": username, "password": password}, client, **headers
        )

    def assert_logged_in_as(self, user, client=None):
        response = (client or self.client).get(ME_URL)
        self.assertEqual(response.status_code, HTTPStatus.OK)
        self.assertEqual(
            response.json(), {"id": user.pk, "username": user.username, "is_staff": user.is_staff}
        )

    def assert_logged_out(self, client=None):
        response = (client or self.client).get(ME_URL)
        self.assertEqual(response.status_code, HTTPStatus.UNAUTHORIZED)

    @contextmanager
    def assert_hashing_outside_transactions(self) -> Iterator[None]:
        """
        Fail unless the code inside hashes passwords, and only outside
        `transaction.atomic()`, which would block every other writer meanwhile.
        """
        outer_blocks = len(connection.atomic_blocks)  # the test's own transactions
        blocks_while_hashing = []
        encode = PBKDF2PasswordHasher.encode

        def spy(hasher, *args, **kwargs):
            blocks_while_hashing.append(len(connection.atomic_blocks))
            return encode(hasher, *args, **kwargs)

        with mock.patch.object(PBKDF2PasswordHasher, "encode", spy):
            yield
        self.assertTrue(blocks_while_hashing, "No password was hashed")
        self.assertEqual(set(blocks_while_hashing), {outer_blocks})


class CsrfTests(AuthTestCase):
    def test_sets_cookie(self):
        client = CsrfClient()
        response = client.get(CSRF_URL)
        self.assertEqual(response.status_code, HTTPStatus.OK)
        cookie = response.cookies["csrftoken"].value
        self.assertTrue(cookie)
        self.assertEqual(list(response.json()), ["csrf_token"])

        # Both the token in the body and the cookie's value are accepted
        token = response.json()["csrf_token"]
        self.assertNotEqual(token, cookie)
        response = self.log_in("alice", client=client, x_csrftoken=token)
        self.assertEqual(response.status_code, HTTPStatus.OK)
        self.log_in("bob", client=client, x_csrftoken=client.cookies["csrftoken"].value)
        self.assert_logged_in_as(self.bob, client)

    def test_keeps_the_secret(self):
        for client in (self.client, csrf_client(self.alice)):
            with self.subTest(logged_in=client is not self.client):
                for _ in range(2):
                    response = client.get(CSRF_URL)
                    self.assertEqual(response.status_code, HTTPStatus.OK)
                    self.assertEqual(client.cookies["csrftoken"].value, CSRF_TOKEN)

    def test_replaces_invalid_cookie(self):
        self.client.cookies["csrftoken"] = "not a token"
        response = self.client.get(CSRF_URL)
        self.assertEqual(response.status_code, HTTPStatus.OK)
        self.assertNotEqual(self.client.cookies["csrftoken"].value, "not a token")
        self.assertEqual(self.log_in("alice").status_code, HTTPStatus.OK)

    def test_query_budget(self):
        # None at all: it doesn't even load the session or the user
        for client in (CsrfClient(), csrf_client(self.alice)):
            with self.assertNumQueries(0):
                response = client.get(CSRF_URL)
            self.assertEqual(response.status_code, HTTPStatus.OK)


class LoginTests(AuthTestCase):
    def test_login(self):
        self.assertIsNone(self.alice.last_login)
        response = self.log_in("alice")
        self.assertEqual(response.status_code, HTTPStatus.OK)
        self.assertEqual(response.json(), self.alice_out)
        self.assert_logged_in_as(self.alice)
        self.alice.refresh_from_db()
        self.assertIsNotNone(self.alice.last_login)

        # The response sets a session cookie and rotates the CSRF token
        self.assertIn("sessionid", response.cookies)
        self.assertNotEqual(response.cookies["csrftoken"].value, CSRF_TOKEN)

    def test_wrong_credentials(self):
        inactive = make_user("carol", PASSWORD)
        inactive.is_active = False
        inactive.save()

        for username, password in [
            ("alice", "Wrong-password-1"),
            ("nobody", PASSWORD),
            # Usernames are case-sensitive, also after normalization
            ("Alice", PASSWORD),
            ("Ａlice", PASSWORD),
            # Passwords aren't stripped
            ("alice", f" {PASSWORD} "),
            ("carol", PASSWORD),
        ]:
            with self.subTest(username=username, password=password):
                response = self.log_in(username, password)
                self.assertEqual(response.status_code, HTTPStatus.BAD_REQUEST)
                self.assertEqual(response.json(), INVALID_CREDENTIALS)
                self.assertNotIn("sessionid", response.cookies)
                self.assert_logged_out()

    def test_username_is_normalized(self):
        # Like the old form and registration: surrounding whitespace is
        # stripped, and NFKC normalization turns full-width letters into ASCII
        # ones
        for username in (" alice ", "\talice\n", "ａlice", " ａｌｉｃｅ"):
            with self.subTest(username=username):
                response = self.log_in(username, client=csrf_client())
                self.assertEqual(response.status_code, HTTPStatus.OK)
                self.assertEqual(response.json(), self.alice_out)

    def test_registered_username_logs_in(self):
        # Whatever the account was registered with logs in to it
        username = " ｃarol "
        self.assertEqual(self.register(username, PASSWORD).status_code, HTTPStatus.CREATED)
        self.post(LOGOUT_URL)
        self.assertEqual(self.log_in(username).status_code, HTTPStatus.OK)
        self.assert_logged_in_as(User.objects.get(username="carol"))

    def test_null_character(self):
        # No username has one, and PostgreSQL refuses it in a query, so the
        # database isn't asked
        for username in ("ali\x00ce", "\x00"):
            with self.subTest(username=username), self.assertNumQueries(0):
                response = self.log_in(username)
            self.assertEqual(response.status_code, HTTPStatus.BAD_REQUEST)
            self.assertEqual(response.json(), INVALID_CREDENTIALS)

    def test_switches_user(self):
        client = csrf_client(self.bob)
        self.assertEqual(self.log_in("alice", client=client).status_code, HTTPStatus.OK)
        self.assert_logged_in_as(self.alice, client)

    def test_wrong_credentials_keep_the_session(self):
        client = csrf_client(self.bob)
        response = self.log_in("alice", "Wrong-password-1", client=client)
        self.assertEqual(response.status_code, HTTPStatus.BAD_REQUEST)
        self.assert_logged_in_as(self.bob, client)

    def test_invalid_body(self):
        for payload, errors in [
            (
                {},
                [
                    (USERNAME_LOC, "Field required", "missing"),
                    (PASSWORD_LOC, "Field required", "missing"),
                ],
            ),
            (
                {"username": "", "password": ""},
                [
                    (USERNAME_LOC, "String should have at least 1 character", "string_too_short"),
                    (PASSWORD_LOC, "String should have at least 1 character", "string_too_short"),
                ],
            ),
            (
                # Blank after stripping
                {"username": " \t ", "password": PASSWORD},
                [(USERNAME_LOC, "String should have at least 1 character", "string_too_short")],
            ),
            (
                {"username": 1, "password": PASSWORD},
                [(USERNAME_LOC, "Input should be a valid string", "string_type")],
            ),
            (
                {"username": "alice", "password": 1},
                [(PASSWORD_LOC, "Input should be a valid string", "string_type")],
            ),
        ]:
            with self.subTest(payload=payload):
                response = self.post(LOGIN_URL, payload)
                self.assertEqual(response.status_code, HTTPStatus.UNPROCESSABLE_CONTENT)
                self.assertEqual(response.json(), validation_error(*errors))

        response = self.post(LOGIN_URL)
        self.assertEqual(response.status_code, HTTPStatus.UNPROCESSABLE_CONTENT)
        self.assertEqual(
            response.json(), validation_error((["body", "payload"], "Field required", "missing"))
        )
        self.assert_logged_out()

    def test_csrf(self):
        bobs_client = csrf_client(self.bob)
        for client in (self.client, bobs_client):
            with self.subTest(logged_in=client is bobs_client):
                for token in ("", "wrong"):
                    response = self.log_in("alice", client=client, x_csrftoken=token)
                    self.assertEqual(response.status_code, HTTPStatus.FORBIDDEN)
                    self.assertEqual(response.json(), CSRF_FAILED)
        self.assert_logged_out()
        self.assert_logged_in_as(self.bob, bobs_client)

        # Even an invalid body gets 403 first
        response = self.post(LOGIN_URL, {}, x_csrftoken="")
        self.assertEqual(response.status_code, HTTPStatus.FORBIDDEN)

    def test_hashing_outside_transactions(self):
        for username in ("alice", "nobody"):
            with self.subTest(username=username), self.assert_hashing_outside_transactions():
                self.log_in(username, "Wrong-password-1")
        with self.assert_hashing_outside_transactions():
            self.assertEqual(self.log_in("alice").status_code, HTTPStatus.OK)


class LogoutTests(AuthTestCase):
    def test_logout(self):
        client = csrf_client(self.alice)
        response = self.post(LOGOUT_URL, client=client)
        self.assertEqual(response.status_code, HTTPStatus.NO_CONTENT)
        self.assertEqual(response.content, b"")
        self.assert_logged_out(client)

        # The CSRF token stays valid
        self.assertEqual(client.cookies["csrftoken"].value, CSRF_TOKEN)
        self.assertEqual(self.log_in("alice", client=client).status_code, HTTPStatus.OK)

    def test_idempotent(self):
        client = csrf_client(self.alice)
        for _ in range(2):
            response = self.post(LOGOUT_URL, client=client)
            self.assertEqual(response.status_code, HTTPStatus.NO_CONTENT)
        response = self.post(LOGOUT_URL)
        self.assertEqual(response.status_code, HTTPStatus.NO_CONTENT)

    def test_keeps_ticket(self):
        Ticket.objects.create(user=self.alice, queue=make_queue())
        self.post(LOGOUT_URL, client=csrf_client(self.alice))
        self.assertTrue(Ticket.objects.filter(user=self.alice).exists())

    def test_csrf(self):
        client = csrf_client(self.alice)
        response = self.post(LOGOUT_URL, client=client, x_csrftoken="")
        self.assertEqual(response.status_code, HTTPStatus.FORBIDDEN)
        self.assertEqual(response.json(), CSRF_FAILED)
        self.assert_logged_in_as(self.alice, client)

        response = self.post(LOGOUT_URL, x_csrftoken="")
        self.assertEqual(response.status_code, HTTPStatus.FORBIDDEN)
        self.assertEqual(response.json(), CSRF_FAILED)


class RegisterTests(AuthTestCase):
    def assert_errors(self, response, *errors: tuple[list, str, str]):
        self.assertEqual(response.status_code, HTTPStatus.UNPROCESSABLE_CONTENT)
        self.assertEqual(response.json(), validation_error(*errors))

    def test_register(self):
        response = self.register("carol", "Strong-password-1")
        self.assertEqual(response.status_code, HTTPStatus.CREATED)
        carol = User.objects.get(username="carol")
        self.assertEqual(response.json(), {"id": carol.pk, "username": "carol", "is_staff": False})
        self.assertTrue(carol.check_password("Strong-password-1"))
        self.assertTrue(carol.is_active)
        self.assertFalse(carol.is_staff)
        self.assertEqual((carol.first_name, carol.email), ("", ""))

        # Logged in, with new session and CSRF cookies
        self.assert_logged_in_as(carol)
        self.assertIn("sessionid", response.cookies)
        self.assertNotEqual(response.cookies["csrftoken"].value, CSRF_TOKEN)

    def test_switches_user(self):
        client = csrf_client(self.alice)
        response = self.register("carol", "Strong-password-1", client=client)
        self.assertEqual(response.status_code, HTTPStatus.CREATED)
        self.assert_logged_in_as(User.objects.get(username="carol"), client)

    def test_username_is_normalized(self):
        # Like the old form: surrounding spaces are stripped, and NFKC
        # normalization turns full-width letters into ASCII ones
        response = self.register(" ｃarol ", "Strong-password-1")
        self.assertEqual(response.status_code, HTTPStatus.CREATED)
        self.assertEqual(response.json()["username"], "carol")

    def test_password_rules(self):
        too_short = (
            PASSWORD_LOC,
            "This password is too short. It must contain at least 8 characters.",
            "password_too_short",
        )
        too_common = (PASSWORD_LOC, "This password is too common.", "password_too_common")
        numeric = (
            PASSWORD_LOC,
            "This password is entirely numeric.",
            "password_entirely_numeric",
        )
        too_similar = (
            PASSWORD_LOC,
            "The password is too similar to the username.",
            "password_too_similar",
        )
        no_uppercase = (
            PASSWORD_LOC,
            "Password must contain a capital letter.",
            "password_no_uppercase",
        )
        no_digit = (PASSWORD_LOC, "Password must contain a number.", "password_no_digit")

        for password, errors in [
            ("Short-1", [too_short]),
            ("Password1", [too_common]),
            ("Carolinesmith-1", [too_similar]),
            ("lower-case-1", [no_uppercase]),
            ("No-digits-here", [no_digit]),
            ("no-capital-or-digit", [no_uppercase, no_digit]),
            ("48291736", [numeric, no_uppercase]),
            ("xq", [too_short, no_uppercase, no_digit]),
        ]:
            with self.subTest(password=password):
                self.assert_errors(self.register("carolinesmith", password), *errors)
        self.assertFalse(User.objects.filter(username="carolinesmith").exists())

    def test_empty_password(self):
        # Django reports it on both password fields; the response has it once
        required = "This field is required."
        self.assert_errors(self.register("carol", ""), (PASSWORD_LOC, required, "required"))
        self.assert_errors(
            self.register("", ""),
            (USERNAME_LOC, required, "required"),
            (PASSWORD_LOC, required, "required"),
        )
        self.assert_errors(
            self.register("ALICE", ""),
            (USERNAME_LOC, "A user with that username already exists.", "unique"),
            (PASSWORD_LOC, required, "required"),
        )

    def test_every_error_at_once(self):
        self.assert_errors(
            self.register("alice", "short-1"),
            (USERNAME_LOC, "A user with that username already exists.", "unique"),
            (
                PASSWORD_LOC,
                "This password is too short. It must contain at least 8 characters.",
                "password_too_short",
            ),
            (PASSWORD_LOC, "Password must contain a capital letter.", "password_no_uppercase"),
        )

    def test_username_taken(self):
        for username in ("alice", "Alice", "ALICE", "ａlice"):
            with self.subTest(username=username):
                self.assert_errors(
                    self.register(username, "Strong-password-1"),
                    (USERNAME_LOC, "A user with that username already exists.", "unique"),
                )
        self.assertEqual(User.objects.filter(username__iexact="alice").count(), 1)

    def test_username_rules(self):
        self.assert_errors(
            self.register("carol smith!", "Strong-password-1"),
            (
                USERNAME_LOC,
                "Enter a valid username. This value may contain only letters, numbers, and "
                "@/./+/-/_ characters.",
                "invalid",
            ),
        )
        self.assert_errors(
            self.register("c" * 151, "Strong-password-1"),
            (
                USERNAME_LOC,
                "Ensure this value has at most 150 characters (it has 151).",
                "max_length",
            ),
        )
        response = self.register("c" * 150, "Strong-password-1")
        self.assertEqual(response.status_code, HTTPStatus.CREATED)

    def test_username_taken_while_saving(self):
        # Another request registers the same username after the form's check
        save = UserCreationForm.save

        def register_carol_first(form, *args, **kwargs):
            User.objects.create(username="carol")
            return save(form, *args, **kwargs)

        with mock.patch.object(UserCreationForm, "save", register_carol_first):
            response = self.register("carol", "Strong-password-1")
        self.assert_errors(
            response, (USERNAME_LOC, "A user with that username already exists.", "unique")
        )
        self.assertNotIn("sessionid", response.cookies)
        # Only the failed INSERT was rolled back, so the connection is still
        # usable and the other request's account is kept
        self.assertEqual(User.objects.filter(username="carol").count(), 1)
        self.assert_logged_out()

    def test_integrity_error_while_saving(self):
        with mock.patch.object(User, "save", side_effect=IntegrityError):
            response = self.register("carol", "Strong-password-1")
        self.assert_errors(
            response, (USERNAME_LOC, "A user with that username already exists.", "unique")
        )
        self.assertNotIn("sessionid", response.cookies)
        self.assertFalse(User.objects.filter(username="carol").exists())
        self.assert_logged_out()

    def test_invalid_body(self):
        for payload, errors in [
            (
                {},
                [
                    (USERNAME_LOC, "Field required", "missing"),
                    (PASSWORD_LOC, "Field required", "missing"),
                ],
            ),
            (
                {"username": None, "password": 1},
                [
                    (USERNAME_LOC, "Input should be a valid string", "string_type"),
                    (PASSWORD_LOC, "Input should be a valid string", "string_type"),
                ],
            ),
        ]:
            with self.subTest(payload=payload):
                self.assert_errors(self.post(REGISTER_URL, payload), *errors)
        self.assert_errors(
            self.post(REGISTER_URL), (["body", "payload"], "Field required", "missing")
        )
        self.assertEqual(User.objects.count(), 2)

    def test_csrf(self):
        for client in (self.client, csrf_client(self.alice)):
            with self.subTest(logged_in=client is not self.client):
                response = self.register(
                    "carol", "Strong-password-1", client=client, x_csrftoken=""
                )
                self.assertEqual(response.status_code, HTTPStatus.FORBIDDEN)
                self.assertEqual(response.json(), CSRF_FAILED)
        self.assertFalse(User.objects.filter(username="carol").exists())

    def test_hashing_outside_transactions(self):
        with self.assert_hashing_outside_transactions():
            response = self.register("carol", "Strong-password-1")
        self.assertEqual(response.status_code, HTTPStatus.CREATED)


class MeTests(AuthTestCase):
    def test_logged_in(self):
        response = csrf_client(self.alice).get(ME_URL)
        self.assertEqual(response.status_code, HTTPStatus.OK)
        self.assertEqual(response.json(), self.alice_out)

    def test_staff(self):
        # Staff may open the admin, superuser or not; the app links to it
        User.objects.filter(pk=self.alice.pk).update(is_staff=True)
        response = csrf_client(self.alice).get(ME_URL)
        self.assertEqual(response.status_code, HTTPStatus.OK)
        self.assertEqual(response.json(), {**self.alice_out, "is_staff": True})

        response = self.log_in("alice")
        self.assertEqual(response.status_code, HTTPStatus.OK)
        self.assertEqual(response.json(), {**self.alice_out, "is_staff": True})

    def test_anonymous(self):
        response = self.client.get(ME_URL)
        self.assertEqual(response.status_code, HTTPStatus.UNAUTHORIZED)
        self.assertEqual(response.json(), UNAUTHORIZED)

    def test_query_budget(self):
        client = csrf_client(self.alice)
        with self.assertNumQueries(MIDDLEWARE_QUERIES):
            response = client.get(ME_URL)
        self.assertEqual(response.status_code, HTTPStatus.OK)


class SessionFlowTests(TestCase):
    def test_spa_flow(self):
        # A new visitor, like the SPA at startup: no cookies at all
        client = CsrfClient()
        self.assertEqual(client.get(CSRF_URL).status_code, HTTPStatus.OK)
        self.assertEqual(client.get(ME_URL).status_code, HTTPStatus.UNAUTHORIZED)

        response = client.post(
            REGISTER_URL,
            {"username": "carol", "password": "Strong-password-1"},
            content_type="application/json",
        )
        self.assertEqual(response.status_code, HTTPStatus.CREATED)
        self.assertEqual(client.get(ME_URL).json()["username"], "carol")

        self.assertEqual(client.post(LOGOUT_URL).status_code, HTTPStatus.NO_CONTENT)
        self.assertEqual(client.get(ME_URL).status_code, HTTPStatus.UNAUTHORIZED)

        response = client.post(
            LOGIN_URL,
            {"username": "carol", "password": "Strong-password-1"},
            content_type="application/json",
        )
        self.assertEqual(response.status_code, HTTPStatus.OK)
        self.assertEqual(client.get(ME_URL).json()["username"], "carol")


class CustomPasswordValidatorTests(TestCase):
    def test_valid(self):
        CustomPasswordValidator().validate("Strong-password-1")
        CustomPasswordValidator().validate("Été1")  # any script's capitals and digits

    def test_both_errors_at_once(self):
        with self.assertRaises(ValidationError) as caught:
            CustomPasswordValidator().validate("password")
        self.assertEqual(
            [(error.message, error.code) for error in caught.exception.error_list],
            [
                ("Password must contain a capital letter.", "password_no_uppercase"),
                ("Password must contain a number.", "password_no_digit"),
            ],
        )

    def test_one_error(self):
        for password, code in [
            ("password-1", "password_no_uppercase"),
            ("Password", "password_no_digit"),
        ]:
            with self.subTest(password=password):
                with self.assertRaises(ValidationError) as caught:
                    CustomPasswordValidator().validate(password)
                self.assertEqual([error.code for error in caught.exception.error_list], [code])

    def test_help_text(self):
        self.assertEqual(
            CustomPasswordValidator().get_help_text(),
            "Your password must contain a capital letter and a number.",
        )


class AuthOpenApiTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.schema = api.get_openapi_schema()

    def test_paths(self):
        paths = self.schema["paths"]
        expected = {
            (CSRF_URL, "get"): ({200}, None),
            (LOGIN_URL, "post"): ({200, 400, 403, 422, 429}, [{"CsrfAuth": []}]),
            (LOGOUT_URL, "post"): ({204, 403}, [{"CsrfAuth": []}]),
            (REGISTER_URL, "post"): ({201, 403, 422, 429}, [{"CsrfAuth": []}]),
            (ME_URL, "get"): ({200, 401}, [{"SessionAuth": []}]),
        }
        for (url, method), (statuses, security) in expected.items():
            with self.subTest(url=url, method=method):
                self.assertEqual(list(paths[url]), [method])
                operation = paths[url][method]
                self.assertEqual(operation["tags"], ["auth"])
                self.assertEqual(operation.get("security"), security)
                self.assertEqual(set(operation["responses"]), statuses)
                for status in statuses - {200, 201, 204}:
                    self.assertEqual(
                        operation["responses"][status]["content"]["application/json"]["schema"],
                        {"$ref": "#/components/schemas/ErrorOut"},
                    )

    def test_bodies(self):
        paths = self.schema["paths"]

        def response_schema(url, method, status):
            return paths[url][method]["responses"][status]["content"]["application/json"]["schema"]

        def request_schema(url):
            return paths[url]["post"]["requestBody"]["content"]["application/json"]["schema"]

        self.assertEqual(
            response_schema(CSRF_URL, "get", 200), {"$ref": "#/components/schemas/CsrfOut"}
        )
        current_user_out = {"$ref": "#/components/schemas/CurrentUserOut"}
        self.assertEqual(response_schema(LOGIN_URL, "post", 200), current_user_out)
        self.assertEqual(response_schema(REGISTER_URL, "post", 201), current_user_out)
        self.assertEqual(response_schema(ME_URL, "get", 200), current_user_out)
        self.assertNotIn("content", paths[LOGOUT_URL]["post"]["responses"][204])
        self.assertNotIn("requestBody", paths[LOGOUT_URL]["post"])

        self.assertEqual(request_schema(LOGIN_URL), {"$ref": "#/components/schemas/LoginIn"})
        self.assertEqual(request_schema(REGISTER_URL), {"$ref": "#/components/schemas/RegisterIn"})

    def test_schemas(self):
        schemas = self.schema["components"]["schemas"]
        for name, fields in {
            "CsrfOut": ["csrf_token"],
            "CurrentUserOut": ["id", "username", "is_staff"],
            "LoginIn": ["username", "password"],
            "RegisterIn": ["username", "password"],
        }.items():
            with self.subTest(schema=name):
                self.assertEqual(list(schemas[name]["properties"]), fields)
                self.assertEqual(schemas[name]["required"], fields)
        for field in ("username", "password"):
            self.assertEqual(schemas["LoginIn"]["properties"][field]["minLength"], 1)
            # The form reports empty fields, together with its other errors
            self.assertNotIn("minLength", schemas["RegisterIn"]["properties"][field])

    def test_csrf_auth_scheme(self):
        self.assertEqual(
            self.schema["components"]["securitySchemes"]["CsrfAuth"],
            {"type": "apiKey", "in": "header", "name": "X-CSRFToken"},
        )
