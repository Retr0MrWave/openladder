import os
import re
import tempfile
from pathlib import Path

import brotli
from django.conf import settings
from django.core.checks import Error
from django.core.checks.registry import registry
from django.test import Client, SimpleTestCase, TestCase, override_settings

from openladder import checks, spa, urls

MARKER = "spa-shell-marker"
IMMUTABLE = "max-age=315360000, public, immutable"
SCRIPT = "export const answer = 42;\n" * 20


def write_build(root: Path, marker: str = MARKER) -> None:
    """A small stand-in for `pnpm build`'s output."""
    (root / "_app" / "immutable" / "entry").mkdir(parents=True)
    (root / "200.html").write_text(
        f'<!doctype html><html><head></head><body><div id="app">{marker}</div></body></html>'
    )
    script = root / "_app" / "immutable" / "entry" / "app.abc123.js"
    script.write_text(SCRIPT)
    script.with_name("app.abc123.js.br").write_bytes(brotli.compress(SCRIPT.encode()))
    (root / "_app" / "version.json").write_text('{"version":"1"}')
    (root / "robots.txt").write_text("User-agent: *\nDisallow:\n")


class SpaTestCase(TestCase):
    """Serves a fake build from a temporary directory, in production mode."""

    build = True
    autorefresh = False

    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        if self.build:
            write_build(self.root)
        self.enterContext(
            override_settings(
                SPA_ROOT=self.root,
                WHITENOISE_ROOT=self.root,
                WHITENOISE_AUTOREFRESH=self.autorefresh,
            )
        )
        # WhiteNoise reads its settings when the client's handler is built
        self.client = Client()
        for cached in (spa._load, spa._log_missing_build):
            cached.cache_clear()
            self.addCleanup(cached.cache_clear)

    def assertShell(self, response, marker: str = MARKER):
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response["Content-Type"], "text/html; charset=utf-8")
        self.assertContains(response, marker)
        self.assertEqual(response["Cache-Control"], "no-cache")
        self.assertRegex(response["ETag"], r'^"[0-9a-f]{32}"$')

    def assertNotFound(self, response):
        self.assertEqual(response.status_code, 404)
        self.assertNotIn(MARKER, response.content.decode())


class CatchAllTests(SpaTestCase):
    def test_app_routes_get_the_shell(self):
        for path in [
            "/",
            "/play",
            "/play/3",
            "/play/",
            "/matches/current",
            "/matches/7",
            "/history",
            "/history?page=2",
            "/stats",
            "/stats/1",
            "/stats/1/",
            "/login",
            "/register",
            "/administrators",
            "/apiary",
            "/no/such/page",
            "/v1.2/notes",
        ]:
            with self.subTest(path=path):
                self.assertShell(self.client.get(path))

    def test_old_pages_redirect(self):
        # The old pages' paths lead to the app's pages (matchmaking/test_legacy_urls.py),
        # with or without the slash
        response = self.client.get("/home/")
        self.assertRedirects(response, "/", status_code=301, fetch_redirect_response=False)
        for path, location in [
            ("/matchmaking/match/5", "/matchmaking/match/5/"),
            ("/accounts/login?next=/", "/accounts/login/?next=/"),
            ("/home", "/home/"),
        ]:
            with self.subTest(path=path):
                response = self.client.get(path)
                self.assertRedirects(
                    response, location, status_code=301, fetch_redirect_response=False
                )

    def test_head_and_post(self):
        response = self.client.head("/play")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.content, b"")
        self.assertEqual(self.client.post("/play").status_code, 405)

    def test_etag(self):
        etag = self.client.get("/play")["ETag"]
        response = self.client.get("/matches/7", headers={"if-none-match": etag})
        self.assertEqual(response.status_code, 304)
        self.assertEqual(response.content, b"")

    def test_public_page(self):
        # The same page for everyone: no session, no CSRF cookie, no Vary: Cookie
        response = self.client.get("/play")
        self.assertNotIn("Cookie", response.get("Vary", ""))
        self.assertEqual(response.cookies, {})

    def test_security_headers(self):
        for path in ["/play", "/200.html"]:
            with self.subTest(path=path):
                response = self.client.get(path)
                self.assertEqual(response["X-Frame-Options"], "DENY")
                self.assertEqual(response["X-Content-Type-Options"], "nosniff")

    def test_api(self):
        response = self.client.get("/api/v1/games")
        self.assertEqual(response.status_code, 401)
        self.assertEqual(response.json()["code"], "unauthorized")

    def test_reserved_paths_are_not_found(self):
        for path in [
            "/api",
            "/api/v1/nope",
            "/api/v1/me/",
            "/api/mm/nope/",
            "/ws",
            "/ws/v1/live",
            # /healthz itself is the health check's (openladder/test_health.py)
            "/healthz/",
            "/healthz/x",
            "/static",
            "/static/missing.css",
            "/_app",
            "/_app/immutable/missing.js",
            "/__debug__",
        ]:
            with self.subTest(path=path):
                self.assertNotFound(self.client.get(path))

    def test_files_are_never_the_shell(self):
        for path in ["/favicon.ico", "/apple-touch-icon.png", "/play/app.js", "/wp-login.php"]:
            with self.subTest(path=path):
                self.assertNotFound(self.client.get(path))

    def test_admin_without_slash(self):
        response = self.client.get("/admin")
        self.assertRedirects(response, "/admin/", status_code=301, fetch_redirect_response=False)


class BuildFilesTests(SpaTestCase):
    def test_immutable_files(self):
        path = "/_app/immutable/entry/app.abc123.js"
        response = self.client.get(path)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response["Cache-Control"], IMMUTABLE)
        self.assertEqual(b"".join(response.streaming_content).decode(), SCRIPT)

        response = self.client.get(path, headers={"accept-encoding": "gzip, br"})
        self.assertEqual(response["Content-Encoding"], "br")
        self.assertIn("Accept-Encoding", response["Vary"])
        self.assertEqual(brotli.decompress(b"".join(response.streaming_content)).decode(), SCRIPT)

    def test_files_that_must_not_be_cached(self):
        for path in ["/_app/version.json", "/200.html"]:
            with self.subTest(path=path):
                response = self.client.get(path)
                self.assertEqual(response.status_code, 200)
                self.assertEqual(response["Cache-Control"], "no-cache")

    def test_other_files(self):
        response = self.client.get("/robots.txt")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response["Cache-Control"], "max-age=60, public")
        self.assertNotIn("X-Frame-Options", response)

    def test_static_files(self):
        static_root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        (static_root / "admin" / "css").mkdir(parents=True)
        (static_root / "admin" / "css" / "base.css").write_text("body { color: black; }")
        with override_settings(STATIC_ROOT=static_root):
            response = Client().get("/static/admin/css/base.css")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response["Cache-Control"], "max-age=60, public")


class MissingBuildTests(SpaTestCase):
    build = False

    def test_missing_build(self):
        with self.assertLogs("openladder.spa", "ERROR") as logs:
            for path in ["/play", "/history", "/play"]:
                response = self.client.get(path)
                self.assertEqual(response.status_code, 503)
                self.assertEqual(response["Content-Type"], "text/plain; charset=utf-8")
                self.assertContains(response, "pnpm --dir frontend build", status_code=503)
                self.assertNotIn("ETag", response)
        self.assertEqual(len(logs.records), 1)
        self.assertIn(str(self.root), logs.output[0])

    def test_missing_build_with_autorefresh(self):
        with self.settings(WHITENOISE_AUTOREFRESH=True), self.assertLogs("openladder.spa", "ERROR"):
            response = Client().get("/play")
        self.assertContains(response, "pnpm --dir frontend build", status_code=503)


class RebuildTests(SpaTestCase):
    def rebuild(self, marker: str) -> None:
        page = self.root / "200.html"
        mtime = page.stat().st_mtime_ns
        page.write_text(f"<!doctype html><body>{marker}</body>")
        os.utime(page, ns=(mtime + 10**9, mtime + 10**9))

    def test_production_reads_the_page_once(self):
        # WhiteNoise indexes the build once, so the page must come from the same build
        self.assertShell(self.client.get("/play"))
        self.rebuild("rebuilt")
        self.assertShell(self.client.get("/play"))
        spa._load.cache_clear()  # what a restart does
        self.assertShell(self.client.get("/play"), "rebuilt")

    def test_autorefresh_reads_a_new_page(self):
        # In development (DEBUG), a rebuild shows up at once
        with self.settings(WHITENOISE_AUTOREFRESH=True):
            client = Client()
            self.assertShell(client.get("/play"))
            self.rebuild("rebuilt")
            self.assertShell(client.get("/play"), "rebuilt")


class SpaPathTests(SimpleTestCase):
    def test_paths(self):
        for path, expected in [
            ("", True),
            ("play", True),
            ("play/", True),
            ("play/3", True),
            ("matches/current", True),
            ("administrators", True),
            ("apiary", True),
            ("static-pages/x", True),
            ("v1.2/notes", True),
            ("api", False),
            ("api/", False),
            ("api/v1/me/", False),
            ("admin", False),
            ("admin/login/", False),
            ("static/x.css", False),
            ("ws/v1/live", False),
            ("_app/version", False),
            ("healthz", False),
            ("__debug__/", False),
            ("favicon.ico", False),
            ("play/app.js", False),
            ("robots.txt", False),
        ]:
            with self.subTest(path=path):
                self.assertEqual(bool(re.search(spa.SPA_PATH, path)), expected)

    def test_reserved_covers_every_top_level_area(self):
        # The "" include holds only the old pages' redirects, at paths the app doesn't use
        prefixes = {
            str(pattern.pattern).split("/")[0]
            for pattern in urls.urlpatterns
            if str(pattern.pattern) not in ("", spa.SPA_PATH)
        }
        self.assertTrue(prefixes)
        self.assertLessEqual(prefixes, set(spa.RESERVED))
        self.assertIn(settings.STATIC_URL.strip("/").split("/")[0], spa.RESERVED)

    def test_catch_all_is_last(self):
        self.assertEqual(str(urls.urlpatterns[-1].pattern), spa.SPA_PATH)


class DeployCheckTests(SimpleTestCase):
    def setUp(self):
        self.spa_root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.static_root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(override_settings(SPA_ROOT=self.spa_root, STATIC_ROOT=self.static_root))

    def test_registered_for_deploy_only(self):
        self.assertIn(checks.check_spa_build, registry.get_checks(include_deployment_checks=True))
        self.assertIn(checks.check_static_root, registry.get_checks(include_deployment_checks=True))
        self.assertNotIn(checks.check_spa_build, registry.get_checks())
        self.assertNotIn(checks.check_static_root, registry.get_checks())

    def test_spa_build(self):
        [error] = checks.check_spa_build(None)
        self.assertIsInstance(error, Error)
        self.assertEqual(error.id, "openladder.E001")
        self.assertIn("pnpm --dir frontend build", error.hint)

        (self.spa_root / "200.html").write_text("<!doctype html>")
        self.assertEqual(checks.check_spa_build(None), [])

    def test_static_root(self):
        [error] = checks.check_static_root(None)  # empty
        self.assertIsInstance(error, Error)
        self.assertEqual(error.id, "openladder.E002")
        self.assertIn("collectstatic", error.hint)

        with self.settings(STATIC_ROOT=self.static_root / "missing"):
            [error] = checks.check_static_root(None)
            self.assertEqual(error.id, "openladder.E002")

        (self.static_root / "admin").mkdir()
        (self.static_root / "admin" / "base.css").write_text("")
        self.assertEqual(checks.check_static_root(None), [])


class ThrottleRateCheckTests(SimpleTestCase):
    def test_registered_for_every_check(self):
        self.assertIn(checks.check_throttle_rates, registry.get_checks())

    def test_rates(self):
        with self.settings(THROTTLE_RATES={"login": "30/min", "register": "60/hour"}):
            self.assertEqual(checks.check_throttle_rates(None), [])
        with self.settings(THROTTLE_RATES={"login": "30/minute", "register": "60/hr"}):
            [error] = checks.check_throttle_rates(None)
        self.assertIsInstance(error, Error)
        self.assertEqual(error.id, "openladder.E003")
        self.assertIn("'60/hr'", error.msg)
        self.assertIn("OPENLADDER_THROTTLE_REGISTER", error.hint)
