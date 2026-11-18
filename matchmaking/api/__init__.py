"""
The JSON API under /api/v1/, built with Django Ninja.

Endpoints require a logged-in session unless they say otherwise (see
`matchmaking.api.security`). Requests with unsafe methods (POST, PUT, PATCH,
DELETE) must also send the CSRF token from the `csrftoken` cookie in an
`X-CSRFToken` header; `GET /api/v1/auth/csrf` sets the cookie. The login check
comes first: a logged-out client gets 401 `unauthorized`, a logged-in one with
a missing or wrong token gets 403 `csrf_failed`. Errors use the shape described
in `matchmaking.api.errors`.

In debug mode, interactive docs are served at /api/v1/docs.

The schema also describes the messages of the live-updates WebSocket
(`matchmaking.live.events`), so that the frontend's types include them.
"""

from django.conf import settings
from ninja import NinjaAPI

from matchmaking.api import auth, games, matches, queueing, stats
from matchmaking.api.errors import install_error_handlers
from matchmaking.api.security import session_auth
from matchmaking.live import events as live_events


class OpenLadderAPI(NinjaAPI):
    def get_openapi_schema(self, **kwargs):
        schema = super().get_openapi_schema(**kwargs)
        # No operation returns the WebSocket's messages, so Ninja wouldn't list them
        schema["components"]["schemas"].update(live_events.openapi_components())
        return schema


api = OpenLadderAPI(
    title="OpenLadder API",
    version="1",
    auth=session_auth,
    openapi_url="/openapi.json" if settings.DEBUG else None,
    docs_url="/docs" if settings.DEBUG else None,
)
install_error_handlers(api)

for module in (auth, games, queueing, matches, stats):
    api.add_router("", module.router)
