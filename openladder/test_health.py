from http import HTTPStatus
from unittest import mock

from django.db import OperationalError
from django.test import TestCase, override_settings

from openladder import health

# What a production server has, and what a container's own healthcheck sends:
# plain HTTP to 127.0.0.1, which isn't an allowed host
PRODUCTION = override_settings(ALLOWED_HOSTS=["ladder.example.com"], SECURE_SSL_REDIRECT=True)
CONTAINER = {"HTTP_HOST": "127.0.0.1:8000"}


class HealthCheckTests(TestCase):
    def assertHealthy(self, response):
        self.assertEqual(response.status_code, HTTPStatus.OK)
        self.assertEqual(response.content, b"ok\n")
        self.assertEqual(response["Content-Type"], "text/plain; charset=utf-8")
        self.assertEqual(response["Cache-Control"], "no-store")

    def test_healthy(self):
        self.assertHealthy(self.client.get("/healthz"))

    def test_head(self):
        response = self.client.head("/healthz")
        self.assertEqual(response.status_code, HTTPStatus.OK)
        self.assertEqual(response["Cache-Control"], "no-store")

    @PRODUCTION
    def test_any_host_over_plain_http(self):
        self.assertHealthy(self.client.get("/healthz", **CONTAINER))
        # Everything else checks the host first
        self.assertEqual(self.client.get("/api/v1/games", **CONTAINER).status_code, 400)

    @PRODUCTION
    def test_through_the_proxy(self):
        response = self.client.get("/healthz", HTTP_HOST="ladder.example.com", secure=True)
        self.assertHealthy(response)

    def test_no_session_or_cookies(self):
        response = self.client.get("/healthz")
        self.assertEqual(response.cookies, {})
        self.assertNotIn("Vary", response)

    def test_database_unavailable(self):
        with (
            mock.patch.object(health, "connection") as connection,
            self.assertLogs(health.logger, "WARNING") as logs,
        ):
            connection.cursor.side_effect = OperationalError("connection refused")
            response = self.client.get("/healthz", **CONTAINER)
        self.assertEqual(response.status_code, HTTPStatus.SERVICE_UNAVAILABLE)
        self.assertEqual(response.content, b"database unavailable\n")
        self.assertEqual(response["Cache-Control"], "no-store")
        [record] = logs.records
        self.assertIn("connection refused", record.getMessage())

    def test_other_paths_and_methods_pass_through(self):
        for method, path in [("get", "/healthz/"), ("get", "/healthz/db"), ("post", "/healthz")]:
            with self.subTest(method=method, path=path):
                response = getattr(self.client, method)(path)
                self.assertNotEqual(response.status_code, HTTPStatus.OK)
                self.assertNotEqual(response.content, b"ok\n")
