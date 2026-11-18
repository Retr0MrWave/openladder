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

Codes are `ErrorCode` members. Raise `ApiError` from an endpoint to return an
error with its own code, and `ninja.errors.ValidationError` with a list of
`field_error()`s for errors in fields that the schema can't check. Other
exceptions are mapped to their HTTP status, with the snake_cased status phrase
as the code: `bad_request`, `unauthorized`, `forbidden`, `not_found` or
`too_many_requests` (Ninja's throttles; `throttling.py`). Use
`ApiError` for any other status. A status whose phrase isn't an `ErrorCode`
member, e.g. a plain `HttpError(409)`, is a server error (500), so the API
never sends a code that its schema doesn't list.

Declare every error status an endpoint can return with `error_responses()`,
so the OpenAPI schema documents them:

    @router.get("/games/{game_id}", response={200: GameOut, **error_responses(401, 404, 422)})
"""

from enum import StrEnum
from http import HTTPStatus

from django.core.exceptions import PermissionDenied
from django.http import Http404, HttpRequest, HttpResponse
from ninja import NinjaAPI, Schema
from ninja.errors import HttpError, ValidationError


# Every code the API sends. Clients get them as a closed union, so add a member
# before sending a new code. (Not a docstring: it would go into the schema.)
class ErrorCode(StrEnum):
    bad_request = "bad_request"  # 400: the body isn't valid JSON
    invalid_credentials = "invalid_credentials"  # 400
    unauthorized = "unauthorized"  # 401: not logged in
    forbidden = "forbidden"  # 403
    csrf_failed = "csrf_failed"  # 403: missing or wrong CSRF token
    not_found = "not_found"  # 404
    no_current_match = "no_current_match"  # 404
    match_concluded = "match_concluded"  # 409
    scores_already_reported = "scores_already_reported"  # 409
    scores_not_reported = "scores_not_reported"  # 409
    scores_changed = "scores_changed"  # 409
    validation_error = "validation_error"  # 422
    too_many_requests = "too_many_requests"  # 429: wait for Retry-After seconds


class FieldErrorOut(Schema):
    loc: list[str | int]
    msg: str
    type: str


class ErrorOut(Schema):
    code: ErrorCode
    detail: str
    errors: list[FieldErrorOut] | None = None


class ApiError(HttpError):
    """An error response with its own code, e.g. `ApiError(409, ErrorCode.match_concluded, "...")`."""

    def __init__(self, status_code: int, code: ErrorCode, detail: str):
        super().__init__(status_code, detail)
        self.code = code


def error_responses(*statuses: int) -> dict[int, type[ErrorOut]]:
    """The `response` entries for an endpoint's error statuses."""
    return {status: ErrorOut for status in statuses}


def field_error(loc: list[str | int], msg: str, type: str = "invalid") -> dict:
    """
    An error in one field, e.g. `field_error(["body", "payload", "queue_id"],
    "Queue not found", "does_not_exist")`. Raise them in a 422 response with
    `raise ValidationError([field_error(...), ...])`.
    """
    return {"loc": loc, "msg": msg, "type": type}


def install_error_handlers(api: NinjaAPI) -> None:
    """Make `api` return every client error in the `ErrorOut` shape."""

    def error_response(request, status, code=None, detail=None, errors=None) -> HttpResponse:
        status = HTTPStatus(status)
        code = code or status.phrase.lower().replace(" ", "_")
        if code not in ErrorCode:
            raise ValueError(f"{code!r} isn't an ErrorCode: add it, or raise ApiError with one")
        body = {"code": code, "detail": detail or status.phrase}
        if errors is not None:
            body["errors"] = errors
        return api.create_response(request, body, status=status)

    # Also covers Ninja's own errors, e.g. 401 when not logged in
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
