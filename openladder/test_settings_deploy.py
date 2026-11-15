"""
The settings a deployment gets from its environment. Each test imports the
settings in a new Python process, without the developer's `.env`.
"""

import json
import os
import subprocess
import sys
import textwrap

from django.conf import settings
from django.test import SimpleTestCase

PRODUCTION = {
    "DJANGO_DEBUG": "false",
    "DJANGO_SECRET_KEY": "kq2!vZ8@pL5#rT1%" * 4,  # long and varied enough for check --deploy
    "DJANGO_ALLOWED_HOSTS": "ladder.example.com",
}

# Runs in the child process: ignore .env, so only the environment below counts
IGNORE_DOT_ENV = "import environ; environ.Env.read_env = staticmethod(lambda *args, **kwargs: None)"


def run_python(code: str, env: dict[str, str]) -> str:
    base = {
        key: value
        for key, value in os.environ.items()
        if not key.startswith("DJANGO_") and key != "DATABASE_URL"
    }
    result = subprocess.run(
        [sys.executable, "-c", f"{IGNORE_DOT_ENV}\n{textwrap.dedent(code)}"],
        cwd=settings.BASE_DIR,
        env=base | env,
        capture_output=True,
        text=True,
        check=False,
    )
    if result.returncode:
        raise AssertionError(result.stdout + result.stderr)
    return result.stdout


def load_settings(**env: str) -> dict:
    """The settings a process with this environment gets."""
    code = """
        import json
        from openladder import settings
        names = [
            "DEBUG", "SECURE_SSL_REDIRECT", "SESSION_COOKIE_SECURE", "CSRF_COOKIE_SECURE",
            "SECURE_HSTS_SECONDS", "SECURE_HSTS_INCLUDE_SUBDOMAINS", "SECURE_HSTS_PRELOAD",
        ]
        print(json.dumps({name: getattr(settings, name, None) for name in names}))
    """
    return json.loads(run_python(code, env))


class HttpsSettingsTests(SimpleTestCase):
    def test_production(self):
        self.assertEqual(
            load_settings(**PRODUCTION),
            {
                "DEBUG": False,
                "SECURE_SSL_REDIRECT": True,
                "SESSION_COOKIE_SECURE": True,
                "CSRF_COOKIE_SECURE": True,
                "SECURE_HSTS_SECONDS": 60 * 60 * 24 * 365,
                # The domain owner's call, so they stay off
                "SECURE_HSTS_INCLUDE_SUBDOMAINS": None,
                "SECURE_HSTS_PRELOAD": None,
            },
        )

    def test_hsts_seconds(self):
        self.assertEqual(
            load_settings(**PRODUCTION, DJANGO_HSTS_SECONDS="3600")["SECURE_HSTS_SECONDS"], 3600
        )

    def test_https_off(self):
        # To try a production build on http://localhost
        loaded = load_settings(**PRODUCTION, DJANGO_HTTPS="false")
        self.assertFalse(loaded["SECURE_SSL_REDIRECT"])
        self.assertFalse(loaded["SESSION_COOKIE_SECURE"])
        self.assertFalse(loaded["CSRF_COOKIE_SECURE"])
        self.assertIsNone(loaded["SECURE_HSTS_SECONDS"])

    def test_development(self):
        loaded = load_settings(DJANGO_DEBUG="true")
        self.assertTrue(loaded["DEBUG"])
        self.assertFalse(loaded["SECURE_SSL_REDIRECT"])
        self.assertFalse(loaded["SESSION_COOKIE_SECURE"])

    def test_deploy_security_checks_pass(self):
        code = """
            import django
            from django.core.management import call_command
            django.setup()
            call_command("check", deploy=True, tags=["security"], fail_level="WARNING")
        """
        output = run_python(code, PRODUCTION | {"DJANGO_SETTINGS_MODULE": "openladder.settings"})
        self.assertIn("no issues", output)
