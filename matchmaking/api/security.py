"""
Authentication for the JSON API.

Ninja exempts its views from Django's CSRF middleware and checks CSRF only in
its cookie-based auth classes, so an unsafe endpoint with `auth=None` has no
CSRF protection at all. Every endpoint therefore uses one of these:

- `session_auth`, the API's default: a logged-in session is required (401
  `unauthorized` otherwise), and unsafe methods must pass the CSRF check (403
  `csrf_failed`). Login is checked first, so a logged-out client always gets
  401.
- `csrf_auth`, for the endpoints that log in, register and log out: anonymous
  requests are allowed, but the CSRF check always applies.
- `auth=None`, only on GET endpoints that anonymous clients need.
"""

from django.http import HttpRequest
from ninja.security import APIKeyHeader
from ninja.security import SessionAuth as NinjaSessionAuth
from ninja.utils import check_csrf

from matchmaking.api.errors import ApiError, ErrorCode


def enforce_csrf(request: HttpRequest) -> None:
    """
    Run Django's CSRF check (the Origin or Referer, and the `X-CSRFToken`
    header against the `csrftoken` cookie). Safe methods and operations marked
    `csrf_exempt` always pass.
    """
    if getattr(request, "_ninja_csrf_exempt", False):
        return
    # The check reads request.POST, which consumes a form-encoded body. Read the
    # body first so Django keeps a copy for the endpoint's parser, which would
    # otherwise fail with a 500 instead of rejecting the body with a 400.
    _ = request.body
    if check_csrf(request) is not None:
        raise ApiError(
            403, ErrorCode.csrf_failed, "CSRF check failed. Fetch /api/v1/auth/csrf and retry."
        )


class SessionAuth(NinjaSessionAuth):
    """A logged-in session; unsafe methods also need a valid CSRF token."""

    # Ninja checks CSRF here, before the login check; authenticate() checks it
    # after. Its `csrf` flag stays on, which makes the API docs send the token.
    def _get_key(self, request: HttpRequest) -> str | None:
        return request.COOKIES.get(self.param_name)

    def authenticate(self, request: HttpRequest, key: str | None):
        if not request.user.is_authenticated:
            return None
        enforce_csrf(request)
        return request.user


class CsrfAuth(APIKeyHeader):
    """Anyone, logged in or not, with a valid CSRF token on unsafe methods."""

    # Documents the header in the OpenAPI schema; enforce_csrf reads it
    param_name = "X-CSRFToken"

    def authenticate(self, request: HttpRequest, key: str | None):
        enforce_csrf(request)
        return True


session_auth = SessionAuth()
csrf_auth = CsrfAuth()
