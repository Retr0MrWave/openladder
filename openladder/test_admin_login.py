from http import HTTPStatus
from unittest import mock

import time_machine
from django.contrib import admin
from django.contrib.auth import get_user_model
from django.test import Client, TestCase, override_settings

from matchmaking.api import throttling
from matchmaking.api.testing import csrf_client, make_user
from matchmaking.models import Game, Match, Queue
from openladder.admin import OpenLadderAdminSite

User = get_user_model()

ADMIN_LOGIN_URL = "/admin/login/"
API_LOGIN_URL = "/api/v1/auth/login"
PASSWORD = "Test-password-1"
START = 1_800_000_000 - 1_800_000_000 % 3600


@override_settings(THROTTLE_RATES={"login": "3/minute", "register": "2/hour"})
@time_machine.travel(START + 5, tick=False)
class AdminLoginThrottleTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.admin = make_user("admin", PASSWORD)
        User.objects.filter(pk=cls.admin.pk).update(is_staff=True, is_superuser=True)

    def setUp(self):
        self.client = Client(enforce_csrf_checks=True)
        # The login page sets the CSRF cookie that the form posts back
        self.assertEqual(self.client.get(ADMIN_LOGIN_URL).status_code, HTTPStatus.OK)

    def admin_log_in(self, password: str = PASSWORD, **extra):
        """Post the login form as a browser does."""
        form = {
            "username": "admin",
            "password": password,
            "csrfmiddlewaretoken": self.client.cookies["csrftoken"].value,
            "next": "/admin/",
        }
        return self.client.post(ADMIN_LOGIN_URL, form, **extra)

    def assertThrottled(self, response):
        self.assertEqual(response.status_code, HTTPStatus.TOO_MANY_REQUESTS)
        self.assertEqual(response["Retry-After"], "55")
        self.assertEqual(response["Content-Type"], "text/plain; charset=utf-8")
        self.assertContains(response, "Too many login attempts", status_code=429)

    def test_limit_per_address(self):
        for _ in range(3):
            response = self.admin_log_in("wrong")
            self.assertEqual(response.status_code, HTTPStatus.OK)  # the form, with its error
        self.assertThrottled(self.admin_log_in())
        # Another address is unaffected
        response = self.admin_log_in(REMOTE_ADDR="203.0.113.7")
        self.assertRedirects(response, "/admin/", fetch_redirect_response=False)

    def test_shares_the_api_logins_count(self):
        api_client = csrf_client()
        for _ in range(3):
            api_client.post(
                API_LOGIN_URL, {"username": "admin", "password": "wrong"}, "application/json"
            )
        self.assertThrottled(self.admin_log_in())

        api_client = csrf_client()
        response = api_client.post(
            API_LOGIN_URL,
            {"username": "admin", "password": PASSWORD},
            "application/json",
            REMOTE_ADDR="203.0.113.8",
        )
        self.assertEqual(response.status_code, HTTPStatus.OK)
        for _ in range(2):
            self.admin_log_in("wrong", REMOTE_ADDR="203.0.113.8")
        response = api_client.post(
            API_LOGIN_URL,
            {"username": "admin", "password": PASSWORD},
            "application/json",
            REMOTE_ADDR="203.0.113.8",
        )
        self.assertEqual(response.status_code, HTTPStatus.TOO_MANY_REQUESTS)

    def test_the_login_page_is_never_limited(self):
        for _ in range(3):
            self.admin_log_in("wrong")
        for _ in range(5):
            self.assertEqual(self.client.get(ADMIN_LOGIN_URL).status_code, HTTPStatus.OK)

    def test_posts_without_csrf_token_dont_count(self):
        for _ in range(5):
            response = self.client.post(ADMIN_LOGIN_URL, {"username": "admin", "password": "x"})
            self.assertEqual(response.status_code, HTTPStatus.FORBIDDEN)
        response = self.admin_log_in()
        self.assertRedirects(response, "/admin/", fetch_redirect_response=False)

    def test_an_invalid_rate_lets_logins_through(self):
        # `manage.py check` reports it (openladder.E003); staff can still sign in
        self.enterContext(mock.patch.object(throttling, "_last_warning", float("-inf")))
        rates = {"login": "30/minnute", "register": "2/hour"}
        with self.settings(THROTTLE_RATES=rates), self.assertLogs(throttling.logger, "WARNING"):
            for _ in range(4):
                self.assertEqual(self.admin_log_in("wrong").status_code, HTTPStatus.OK)
            response = self.admin_log_in()
        self.assertRedirects(response, "/admin/", fetch_redirect_response=False)


class AdminSiteTests(TestCase):
    def test_default_site(self):
        self.assertIsInstance(admin.site, OpenLadderAdminSite)

    def test_models_are_registered(self):
        for model in (User, Game, Queue, Match):
            with self.subTest(model=model.__name__):
                self.assertTrue(admin.site.is_registered(model))
