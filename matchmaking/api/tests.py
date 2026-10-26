from http import HTTPStatus

from django.contrib.auth import get_user_model
from django.core.exceptions import PermissionDenied
from django.http import Http404
from django.test import Client, TestCase, override_settings
from django.urls import path
from ninja import NinjaAPI, Schema

from matchmaking.api import api
from matchmaking.api.errors import ApiError, install_error_handlers

User = get_user_model()

# An API set up like the real one, with endpoints that fail in different ways
example_api = NinjaAPI(auth=api.auth, urls_namespace="example-api")
install_error_handlers(example_api)


class QueueIn(Schema):
    queue_id: int


@example_api.post("/join")
def join(request, payload: QueueIn):
    return {"queue_id": payload.queue_id}


@example_api.get("/missing")
def missing(request):
    raise Http404("No Match matches the given query.")


@example_api.get("/forbidden")
def forbidden(request):
    raise PermissionDenied


@example_api.get("/conflict")
def conflict(request):
    raise ApiError(HTTPStatus.CONFLICT, "already_queueing", "You are already queueing.")


urlpatterns = [path("api/", example_api.urls)]


@override_settings(ROOT_URLCONF=__name__)
class ErrorResponseTests(TestCase):
    def setUp(self):
        user = User.objects.create_user(username="testuser", password="Test-password-1")
        self.client.force_login(user)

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
            response.json(), {"code": "already_queueing", "detail": "You are already queueing."}
        )


@override_settings(ROOT_URLCONF=__name__)
class CsrfTests(TestCase):
    token = "a" * 32

    def setUp(self):
        user = User.objects.create_user(username="testuser", password="Test-password-1")
        self.client = Client(enforce_csrf_checks=True)
        self.client.force_login(user)
        self.client.cookies["csrftoken"] = self.token

    def post_join(self, **headers):
        return self.client.post(
            "/api/join", {"queue_id": 1}, content_type="application/json", headers=headers
        )

    def test_unsafe_method_without_token(self):
        response = self.post_join()
        self.assertEqual(response.status_code, HTTPStatus.FORBIDDEN)
        self.assertEqual(response.json(), {"code": "forbidden", "detail": "CSRF check Failed"})

    def test_unsafe_method_with_token(self):
        response = self.post_join(x_csrftoken=self.token)
        self.assertEqual(response.status_code, HTTPStatus.OK)
        self.assertEqual(response.json(), {"queue_id": 1})

    def test_safe_method_without_token(self):
        response = self.client.get("/api/conflict")
        self.assertEqual(response.status_code, HTTPStatus.CONFLICT)


class OpenApiSchemaTests(TestCase):
    def test_schema(self):
        schema = api.get_openapi_schema()
        self.assertIn("/api/v1/me", schema["paths"])
        self.assertIn("ErrorOut", schema["components"]["schemas"])
