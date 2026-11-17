"""
Django's admin site, with its login form rate-limited.

Django's admin login has no rate limit of its own, and it guards the accounts
that matter most. `openladder.apps.OpenLadderAdminConfig` makes this the
default site, so `admin.site` and `@admin.register` use it unchanged.
"""

import math

from django.contrib import admin
from django.http import HttpResponse

from matchmaking.api.throttling import FixedWindowThrottle


class OpenLadderAdminSite(admin.AdminSite):
    """Django's admin, whose login form counts against the same per-address limit as the API's login."""

    def login(self, request, extra_context=None):
        # CsrfViewMiddleware has already refused a POST without the token, so
        # such a request never counts
        if request.method == "POST":
            throttle = FixedWindowThrottle("login")
            if not throttle.allow_request(request):
                response = HttpResponse(
                    "Too many login attempts. Wait a minute and try again.\n",
                    status=429,
                    content_type="text/plain; charset=utf-8",
                )
                response["Retry-After"] = str(math.ceil(throttle.wait()))
                return response
        return super().login(request, extra_context)
