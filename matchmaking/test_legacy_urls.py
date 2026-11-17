"""The old pages' addresses, which now lead to the app's pages (matchmaking/urls.py)."""

import tempfile
from pathlib import Path

from django.test import Client, SimpleTestCase, override_settings
from django.views.generic import RedirectView

from matchmaking import urls
from openladder import spa

MARKER = "legacy-shell-marker"

# Old address -> the app's page for it
REDIRECTS = [
    ("/home/", "/"),
    ("/matchmaking/", "/"),
    ("/accounts/profile/", "/"),
    ("/logout/", "/"),
    ("/accounts/logout/", "/"),
    ("/matchmaking/games/", "/play"),
    ("/matchmaking/3/", "/play/3"),
    ("/matchmaking/match/7/", "/matches/7"),
    ("/matchmaking/found_match/", "/matches/current"),
    ("/accounts/login/", "/login"),
    ("/accounts/register/", "/register"),
]


class LegacyUrlTests(SimpleTestCase):
    def setUp(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        (root / "200.html").write_text(f"<!doctype html><body>{MARKER}</body>")
        self.enterContext(override_settings(SPA_ROOT=root, WHITENOISE_ROOT=root))
        self.client = Client()
        spa._load.cache_clear()
        self.addCleanup(spa._load.cache_clear)

    def assertShell(self, response):
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, MARKER)

    def test_redirects(self):
        for old, new in REDIRECTS:
            with self.subTest(old=old):
                response = self.client.get(old)
                self.assertRedirects(response, new, status_code=301, fetch_redirect_response=False)

    def test_redirects_keep_the_query(self):
        for old, new in REDIRECTS:
            with self.subTest(old=old):
                response = self.client.get(f"{old}?next=/history&page=2")
                self.assertRedirects(
                    response,
                    f"{new}?next=/history&page=2",
                    status_code=301,
                    fetch_redirect_response=False,
                )

    def test_head(self):
        response = self.client.head("/matchmaking/match/7/")
        self.assertRedirects(response, "/matches/7", status_code=301, fetch_redirect_response=False)

    def test_without_the_slash(self):
        # The old pages linked with a trailing slash; without one, the slash
        # comes first, then the redirect
        response = self.client.get("/matchmaking/match/7?x=1", follow=True)
        self.assertEqual(
            response.redirect_chain,
            [("/matchmaking/match/7/?x=1", 301), ("/matches/7?x=1", 301)],
        )
        self.assertShell(response)

    def test_only_redirects(self):
        for pattern in urls.urlpatterns:
            with self.subTest(pattern=str(pattern.pattern)):
                self.assertIs(pattern.callback.view_class, RedirectView)
                self.assertIs(pattern.callback.view_initkwargs["permanent"], True)
                self.assertIs(pattern.callback.view_initkwargs["query_string"], True)

    def test_app_pages(self):
        # The app's router handles these itself, and drops the trailing slash
        for path in ["/", "/stats/", "/stats/1/", "/accounts/password_reset/"]:
            with self.subTest(path=path):
                self.assertShell(self.client.get(path))

    def test_old_endpoints_are_gone(self):
        for path in ["/api/mm/start_queueing/", "/api/mm/get_match_data/", "/api/stats/x/"]:
            with self.subTest(path=path):
                for response in (self.client.get(path), self.client.post(path)):
                    self.assertEqual(response.status_code, 404)
                    self.assertNotContains(response, MARKER, status_code=404)
