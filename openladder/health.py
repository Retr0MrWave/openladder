"""
The health check: `GET /healthz` answers `ok` when the app server can reach
the database, and 503 `database unavailable` when it can't.

A middleware listed first, so it answers before anything reads the host or
redirects to HTTPS: a container's own healthcheck asks over plain HTTP, at
127.0.0.1, and needs neither an ALLOWED_HOSTS entry nor HTTPS. It doesn't
check Redis, which the site works without.

Public on purpose: it tells nobody more than whether the site works.
"""

import logging

from django.db import DatabaseError, connection
from django.http import HttpRequest, HttpResponse

logger = logging.getLogger(__name__)

PATH = "/healthz"


class HealthCheckMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request: HttpRequest) -> HttpResponse:
        if request.path_info != PATH or request.method not in ("GET", "HEAD"):
            return self.get_response(request)
        try:
            with connection.cursor() as cursor:
                cursor.execute("SELECT 1")
        except DatabaseError as error:
            logger.warning("Health check failed: the database is unavailable: %s", error)
            response = HttpResponse("database unavailable\n", status=503)
        else:
            response = HttpResponse("ok\n")
        response["Content-Type"] = "text/plain; charset=utf-8"
        response["Cache-Control"] = "no-store"
        return response
