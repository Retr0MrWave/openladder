"""
Serving the SvelteKit app (frontend/build/) from Django.

WhiteNoise serves the build's files from the site root. Every other GET to a
path outside the API, the admin, static files, the WebSocket endpoint and the
health check gets the app's fallback page, 200.html, and the app's router takes
over in the browser. Paths with a file extension never get the page: a missing
script or icon must be a 404, or a tab left open over a deploy would get HTML
for an old chunk instead of reloading.

The catch-all is the last URL pattern, so other views keep their paths.
"""

import hashlib
import logging
import re
from functools import cache, lru_cache
from pathlib import Path

from django.conf import settings
from django.http import HttpRequest, HttpResponse, HttpResponsePermanentRedirect
from django.urls import is_valid_path
from django.utils.http import escape_leading_slashes
from django.views.decorators.common import no_append_slash
from django.views.decorators.http import condition, require_safe

logger = logging.getLogger(__name__)

# First path segments the app never handles. frontend/vite.config.ts's dev
# proxy sends the ones Django answers in development to Django: keep both in sync.
RESERVED = ("api", "admin", "static", "ws", "_app", "healthz", "__debug__")
SPA_PATH = rf"^(?!(?:{'|'.join(map(re.escape, RESERVED))})(?:/|$))(?!.*\.[A-Za-z0-9]+$)"

MISSING_BUILD = (
    "The frontend isn't built. Run `pnpm --dir frontend build`, "
    "or use the dev server: `pnpm --dir frontend dev`, then http://localhost:5173.\n"
)


@lru_cache(maxsize=8)
def _load(path: Path, mtime_ns: int | None) -> tuple[bytes, str] | None:
    try:
        body = path.read_bytes()
    except FileNotFoundError:
        return None
    return body, f'"{hashlib.sha256(body).hexdigest()[:32]}"'


def fallback_page() -> tuple[bytes, str] | None:
    """
    200.html and its ETag, or None without a build.

    With WhiteNoise's autorefresh (on with DEBUG) the page is read again
    whenever it changes, so a rebuild shows up in development at once.
    Otherwise it is read once per process, like WhiteNoise's file index: the
    page and the files it references always come from the same build, and a
    new build takes effect when the server restarts.
    """
    path = Path(settings.SPA_ROOT) / "200.html"
    if not getattr(settings, "WHITENOISE_AUTOREFRESH", settings.DEBUG):
        # Cached per path, so tests that point SPA_ROOT elsewhere get their own entry
        return _load(path, None)
    try:
        return _load(path, path.stat().st_mtime_ns)
    except FileNotFoundError:
        return None


@cache
def _log_missing_build(path: Path) -> None:
    logger.error("No frontend build at %s: app pages answer 503", path)


def _slash_redirect(request: HttpRequest) -> HttpResponse | None:
    """
    The APPEND_SLASH redirect to another view (/accounts/login to
    /accounts/login/). CommonMiddleware only redirects a 404, and the
    catch-all answers these paths.
    """
    if not settings.APPEND_SLASH or request.path_info.endswith("/"):
        return None
    match = is_valid_path(f"{request.path_info}/", getattr(request, "urlconf", None))
    if not match or not getattr(match.func, "should_append_slash", True):
        return None
    return HttpResponsePermanentRedirect(
        escape_leading_slashes(request.get_full_path(force_append_slash=True))
    )


def _etag(request: HttpRequest) -> str | None:
    page = fallback_page()
    return page[1] if page else None


@condition(etag_func=_etag)  # If-None-Match: 304
def _serve(request: HttpRequest) -> HttpResponse:
    page = fallback_page()
    if page is None:
        _log_missing_build(Path(settings.SPA_ROOT))
        return HttpResponse(MISSING_BUILD, status=503, content_type="text/plain; charset=utf-8")
    response = HttpResponse(page[0], content_type="text/html; charset=utf-8")
    # Revalidate on every load, so a deploy shows up at once
    response["Cache-Control"] = "no-cache"
    return response


# CommonMiddleware's APPEND_SLASH would otherwise send /favicon.ico, a 404, to
# /favicon.ico/, which the catch-all answers
@no_append_slash
@require_safe  # GET and HEAD: a POST to /play is a bug or a probe
def spa(request: HttpRequest) -> HttpResponse:
    """The app's fallback page, for any path the app's router handles."""
    redirect = _slash_redirect(request)
    return redirect if redirect is not None else _serve(request)
