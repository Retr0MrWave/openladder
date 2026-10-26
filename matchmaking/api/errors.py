"""
Error responses for the JSON API.

Every error response has the same shape, so clients can handle them in one
place. `code` is a stable identifier to branch on, `detail` is a message for
people:

    {"code": "not_found", "detail": "Not Found"}

Validation errors (422) also list what was wrong with each field:

    {
        "code": "validation_error",
        "detail": "Invalid input",
        "errors": [{"loc": ["body", "payload", "queue_id"], "msg": "Field required", "type": "missing"}]
    }

Raise `ApiError` from an endpoint to return an error with its own code. Other
exceptions are mapped to their HTTP status, with the snake_cased status phrase
as the code (`unauthorized`, `forbidden`, `not_found`, `conflict`, ...).
"""

from http import HTTPStatus

from django.core.exceptions import PermissionDenied
from django.http import Http404, HttpRequest, HttpResponse
from ninja import NinjaAPI, Schema
from ninja.errors import HttpError, ValidationError


class FieldErrorOut(Schema):
    loc: list[str | int]
    msg: str
    type: str


class ErrorOut(Schema):
    code: str
    detail: str
    errors: list[FieldErrorOut] | None = None


class ApiError(HttpError):
    """An error response with its own code, e.g. `ApiError(409, "already_queueing", "...")`."""

    def __init__(self, status_code: int, code: str, detail: str):
        super().__init__(status_code, detail)
        self.code = code


def install_error_handlers(api: NinjaAPI) -> None:
    """Make `api` return every client error in the `ErrorOut` shape."""

    def error_response(request, status, code=None, detail=None, errors=None) -> HttpResponse:
        status = HTTPStatus(status)
        body = {
            "code": code or status.phrase.lower().replace(" ", "_"),
            "detail": detail or status.phrase,
        }
        if errors is not None:
            body["errors"] = errors
        return api.create_response(request, body, status=status)

    # Also covers Ninja's own errors: 401 when not logged in, 403 on a failed CSRF check
    @api.exception_handler(HttpError)
    def http_error(request: HttpRequest, exc: HttpError) -> HttpResponse:
        return error_response(
            request, exc.status_code, code=getattr(exc, "code", None), detail=exc.message
        )

    @api.exception_handler(ValidationError)
    def validation_error(request: HttpRequest, exc: ValidationError) -> HttpResponse:
        errors = [{"loc": e["loc"], "msg": e["msg"], "type": e["type"]} for e in exc.errors]
        return error_response(
            request,
            HTTPStatus.UNPROCESSABLE_CONTENT,
            code="validation_error",
            detail="Invalid input",
            errors=errors,
        )

    # Like Django's own error pages, don't show these exceptions' messages, which
    # can reveal internals (e.g. "No Match matches the given query.")
    @api.exception_handler(Http404)
    def not_found(request: HttpRequest, exc: Http404) -> HttpResponse:
        return error_response(request, HTTPStatus.NOT_FOUND)

    @api.exception_handler(PermissionDenied)
    def permission_denied(request: HttpRequest, exc: PermissionDenied) -> HttpResponse:
        return error_response(request, HTTPStatus.FORBIDDEN)
