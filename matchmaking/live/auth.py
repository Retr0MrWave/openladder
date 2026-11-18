"""
Who opened a WebSocket: the user of the session cookie that the handshake
carries, checked once, when the socket connects.

Not Channels' `AuthMiddlewareStack`: like `django.contrib.auth.get_user()`, it
flushes a session whose hash doesn't match, and unlike Django it ignores
`SECRET_KEY_FALLBACKS`, so a socket that connected while the secret key was
being rotated would sign its user out of the whole site. This only reads.
"""

from importlib import import_module

from channels.db import database_sync_to_async
from django.conf import settings
from django.contrib.auth import (
    BACKEND_SESSION_KEY,
    HASH_SESSION_KEY,
    SESSION_KEY,
    get_user_model,
    load_backend,
)
from django.contrib.auth.models import AnonymousUser
from django.core.exceptions import ValidationError
from django.http.cookie import parse_cookie
from django.utils.crypto import constant_time_compare

from matchmaking.live.publish import session_hash


def session_user(session_key: str | None):
    """
    The active user that a session belongs to, or None. Read-only: unlike
    `django.contrib.auth.get_user()`, it never flushes or cycles the session,
    because the HTTP side owns it and a WebSocket can't set cookies. Like
    Django, it accepts hashes made with `SECRET_KEY_FALLBACKS`.
    """
    if not session_key:
        return None
    # Empty if the session is missing or has expired
    data = import_module(settings.SESSION_ENGINE).SessionStore(session_key).load()
    backend_path = data.get(BACKEND_SESSION_KEY)
    if backend_path not in settings.AUTHENTICATION_BACKENDS:
        return None
    try:
        user_id = get_user_model()._meta.pk.to_python(data[SESSION_KEY])
    except KeyError, ValidationError:
        return None
    # ModelBackend gives None for an inactive user
    user = load_backend(backend_path).get_user(user_id)
    stored_hash = data.get(HASH_SESSION_KEY)
    if user is None or not stored_hash:
        return None
    hashes = [user.get_session_auth_hash(), *user.get_session_auth_fallback_hash()]
    return user if any(constant_time_compare(stored_hash, h) for h in hashes) else None


def header(scope: dict, name: bytes) -> str:
    """A request header from an ASGI scope, or "" without one."""
    for key, value in scope.get("headers", []):
        if key == name:
            return value.decode("latin-1")
    return ""


class SessionUserMiddleware:
    """
    Sets `scope["user"]` (`AnonymousUser` without a valid session) and
    `scope["session_hash"]` (`session_hash()` of the session, None without a
    user).
    """

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        session_key = parse_cookie(header(scope, b"cookie")).get(settings.SESSION_COOKIE_NAME)
        user = await database_sync_to_async(session_user)(session_key)
        scope = {
            **scope,
            "user": user or AnonymousUser(),
            "session_hash": session_hash(session_key) if user else None,
        }
        return await self.app(scope, receive, send)
