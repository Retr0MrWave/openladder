"""
The WebSocket's CSRF protection. A browser sends a site's cookies with a
WebSocket handshake whichever page opens it, and no CORS check applies, so a
page on another site could otherwise open a socket as its visitor.
`SameOriginValidator` applies the rule of Django's CSRF check to the
handshake instead: the host must be allowed, and the page's origin must be
this site's own, or one of `CSRF_TRUSTED_ORIGINS`.
"""

from urllib.parse import urlsplit

from django.conf import settings
from django.http.request import split_domain_port, validate_host
from django.utils.http import is_same_domain

from matchmaking.live.auth import header


def allowed_hosts() -> list[str]:
    """`ALLOWED_HOSTS`, with Django's own default for an empty one in debug mode."""
    if settings.DEBUG and not settings.ALLOWED_HOSTS:
        return [".localhost", "127.0.0.1", "[::1]"]
    return settings.ALLOWED_HOSTS


def trusted_origin(origin: str) -> bool:
    """Whether `CSRF_TRUSTED_ORIGINS` lists `origin`, as Django's CSRF check reads it."""
    try:
        parts = urlsplit(origin)
    except ValueError:
        return False
    for trusted in settings.CSRF_TRUSTED_ORIGINS:
        if "*" not in trusted:
            if origin == trusted:
                return True
            continue
        trusted_parts = urlsplit(trusted)
        if trusted_parts.scheme == parts.scheme and is_same_domain(
            parts.netloc, trusted_parts.netloc.lstrip("*")
        ):
            return True
    return False


def same_origin(scope: dict) -> bool:
    """
    Whether the handshake's host is allowed and it comes from a page of this
    site. uvicorn sets the scheme to `wss` for a trusted proxy's
    `X-Forwarded-Proto: https`, so behind TLS only an `https://` page matches.
    """
    host = header(scope, b"host")
    domain, _ = split_domain_port(host)
    if not domain or not validate_host(domain, allowed_hosts()):
        return False
    origin = header(scope, b"origin")
    if not origin:
        return False
    scheme = "https" if scope.get("scheme") == "wss" else "http"
    return origin == f"{scheme}://{host}" or trusted_origin(origin)


class SameOriginValidator:
    """
    Refuses a handshake that fails `same_origin()` before anything else runs:
    the server answers 403, and the browser reports close code 1006.
    """

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "websocket":
            raise ValueError("SameOriginValidator only handles WebSockets")
        if same_origin(scope):
            return await self.app(scope, receive, send)
        # Closing before accepting refuses the handshake
        if (await receive())["type"] == "websocket.connect":
            await send({"type": "websocket.close"})
