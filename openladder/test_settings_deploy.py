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
        if not key.startswith(("DJANGO_", "OPENLADDER_"))
        and key not in ("DATABASE_URL", "REDIS_URL")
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


HTTPS_SETTINGS = [
    "DEBUG",
    "SECURE_SSL_REDIRECT",
    "SESSION_COOKIE_SECURE",
    "CSRF_COOKIE_SECURE",
    "SECURE_HSTS_SECONDS",
    "SECURE_HSTS_INCLUDE_SUBDOMAINS",
    "SECURE_HSTS_PRELOAD",
]


def load_settings(names: list[str] = HTTPS_SETTINGS, **env: str) -> dict:
    """The settings `names` that a process with this environment gets (None if unset)."""
    code = f"""
        import json
        from openladder import settings
        names = {names!r}
        print(json.dumps({{name: getattr(settings, name, None) for name in names}}, default=str))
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


POSTGRES = "postgres://openladder:secret@db:5432/openladder"


class DatabaseSettingsTests(SimpleTestCase):
    def test_postgres_connections_are_pooled(self):
        # Under ASGI each request thread has its own connection
        loaded = load_settings(["DATABASES"], **PRODUCTION, DATABASE_URL=POSTGRES)
        database = loaded["DATABASES"]["default"]
        self.assertEqual(database["ENGINE"], "django.db.backends.postgresql")
        self.assertEqual(database["CONN_MAX_AGE"], 0)  # the pool requires it
        # After PostgreSQL restarts, the pool replaces its dead connections
        self.assertIs(database["CONN_HEALTH_CHECKS"], True)
        self.assertEqual(
            database["OPTIONS"]["pool"], {"min_size": 1, "max_size": 10, "timeout": 10}
        )

    def test_sqlite_isnt_pooled(self):
        database = load_settings(["DATABASES"], **PRODUCTION)["DATABASES"]["default"]
        self.assertEqual(database["ENGINE"], "django.db.backends.sqlite3")
        self.assertEqual(database["OPTIONS"], {"transaction_mode": "IMMEDIATE"})


class CacheSettingsTests(SimpleTestCase):
    def test_redis(self):
        loaded = load_settings(["CACHES"], **PRODUCTION, REDIS_URL="redis://redis:6379/0")
        self.assertEqual(
            loaded["CACHES"],
            {
                "default": {
                    "BACKEND": "django.core.cache.backends.redis.RedisCache",
                    "LOCATION": "redis://redis:6379/0",
                    "KEY_PREFIX": "openladder",
                    # A dead Redis must not hold up a login for long
                    "OPTIONS": {"socket_connect_timeout": 1, "socket_timeout": 1},
                }
            },
        )

    def test_without_redis(self):
        # Django's default: a cache in each process's memory
        self.assertIsNone(load_settings(["CACHES"], **PRODUCTION)["CACHES"])


class ProxyAndKeySettingsTests(SimpleTestCase):
    NAMES = ["NINJA_NUM_PROXIES", "SECRET_KEY_FALLBACKS", "CSRF_TRUSTED_ORIGINS"]

    def test_defaults(self):
        self.assertEqual(
            load_settings(self.NAMES, **PRODUCTION),
            {
                # Never X-Forwarded-For itself: uvicorn applies a trusted proxy's
                "NINJA_NUM_PROXIES": 0,
                "SECRET_KEY_FALLBACKS": [],
                "CSRF_TRUSTED_ORIGINS": [],
            },
        )

    def test_from_the_environment(self):
        loaded = load_settings(
            self.NAMES,
            **PRODUCTION,
            DJANGO_SECRET_KEY_FALLBACKS="old-key-1,old-key-2",
            DJANGO_CSRF_TRUSTED_ORIGINS="https://ladder.example.com,https://www.example.com",
        )
        self.assertEqual(loaded["SECRET_KEY_FALLBACKS"], ["old-key-1", "old-key-2"])
        self.assertEqual(
            loaded["CSRF_TRUSTED_ORIGINS"],
            ["https://ladder.example.com", "https://www.example.com"],
        )

    def test_empty_values(self):
        # What compose.yaml passes when .env doesn't set them
        loaded = load_settings(
            self.NAMES, **PRODUCTION, DJANGO_SECRET_KEY_FALLBACKS="", DJANGO_CSRF_TRUSTED_ORIGINS=""
        )
        self.assertEqual(loaded["SECRET_KEY_FALLBACKS"], [])
        self.assertEqual(loaded["CSRF_TRUSTED_ORIGINS"], [])


class ThrottleSettingsTests(SimpleTestCase):
    def test_defaults(self):
        self.assertEqual(
            load_settings(["THROTTLE_RATES"], **PRODUCTION)["THROTTLE_RATES"],
            {"login": "30/minute", "register": "60/hour"},
        )

    def test_from_the_environment(self):
        loaded = load_settings(
            ["THROTTLE_RATES"],
            **PRODUCTION,
            OPENLADDER_THROTTLE_LOGIN="5/minute",
            OPENLADDER_THROTTLE_REGISTER="10/day",
        )
        self.assertEqual(loaded["THROTTLE_RATES"], {"login": "5/minute", "register": "10/day"})

    def test_invalid_values_fail_the_checks(self):
        # Every command that runs checks, not only `check --deploy`: migrate and
        # run_matchmaker then stop instead of the app letting every login through
        env = PRODUCTION | {"OPENLADDER_THROTTLE_LOGIN": "30/minnute"}
        self.assertEqual(check_ids(["security"], False, env), ["openladder.E003"])
        env["OPENLADDER_THROTTLE_REGISTER"] = "60 per hour"
        self.assertEqual(check_ids(["security"], False, env), ["openladder.E003"] * 2)

    def test_valid_values_pass_the_checks(self):
        env = PRODUCTION | {
            "OPENLADDER_THROTTLE_LOGIN": "30/min",
            "OPENLADDER_THROTTLE_REGISTER": "5/10m",
        }
        self.assertEqual(check_ids(["security"], False, env), [])


class LoggingSettingsTests(SimpleTestCase):
    def loggers(self, **env: str) -> dict:
        return load_settings(["LOGGING"], **PRODUCTION, **env)["LOGGING"]["loggers"]

    def test_levels(self):
        loggers = self.loggers()
        self.assertEqual(loggers["matchmaking"]["level"], "INFO")
        self.assertEqual(loggers["django"]["level"], "INFO")
        self.assertEqual(loggers["django.security.DisallowedHost"]["handlers"], ["null"])

        loggers = self.loggers(DJANGO_LOG_LEVEL="DEBUG")
        self.assertEqual(loggers["matchmaking"]["level"], "DEBUG")
        self.assertEqual(loggers["openladder"]["level"], "DEBUG")


def check_ids(tags: list[str], deploy: bool, env: dict[str, str]) -> list[str]:
    """The ids of the checks with these tags that fail in a process with this environment."""
    code = f"""
        import django
        from django.core.checks import run_checks
        django.setup()
        messages = run_checks(tags={tags!r}, include_deployment_checks={deploy!r})
        print(" ".join(message.id for message in messages))
    """
    return run_python(code, env | {"DJANGO_SETTINGS_MODULE": "openladder.settings"}).split()


def deploy_check_ids(tags: list[str], **env: str) -> list[str]:
    """The ids of the deploy checks with these tags that fail in a process with this environment."""
    return check_ids(tags, True, env)


class RedisDeployCheckTests(SimpleTestCase):
    def test_warns_without_redis(self):
        self.assertEqual(deploy_check_ids(["caches"], **PRODUCTION), ["openladder.W010"])

    def test_quiet_with_redis(self):
        ids = deploy_check_ids(["caches"], **PRODUCTION, REDIS_URL="redis://redis:6379/0")
        self.assertEqual(ids, [])

    def test_quiet_in_development(self):
        self.assertEqual(deploy_check_ids(["caches"], DJANGO_DEBUG="true"), [])
