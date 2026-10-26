"""
The JSON API under /api/v1/, built with Django Ninja.

Endpoints require a logged-in session unless they pass `auth=None`. Requests
with unsafe methods (POST, PUT, PATCH, DELETE) to those endpoints must also
send the CSRF token in an `X-CSRFToken` header. Errors use the shape described
in `matchmaking.api.errors`.

In debug mode, interactive docs are served at /api/v1/docs.
"""

from django.conf import settings
from ninja import NinjaAPI
from ninja.security import django_auth

from matchmaking.api import auth
from matchmaking.api.errors import install_error_handlers

api = NinjaAPI(
    title="OpenLadder API",
    version="1",
    auth=django_auth,
    openapi_url="/openapi.json" if settings.DEBUG else None,
    docs_url="/docs" if settings.DEBUG else None,
)
install_error_handlers(api)

api.add_router("", auth.router)
