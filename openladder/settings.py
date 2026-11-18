"""
Django settings for the OpenLadder project.

Configuration is read from environment variables, or from a `.env` file in
the project root. See `.env.example` for the available options.

For more information on this file, see
https://docs.djangoproject.com/en/6.1/topics/settings/
"""

from importlib.util import find_spec
from pathlib import Path

import environ

from openladder.static_headers import add_headers

BASE_DIR = Path(__file__).resolve().parent.parent

env = environ.Env()
environ.Env.read_env(BASE_DIR / ".env")

DEBUG = env.bool("DJANGO_DEBUG", default=False)

if DEBUG:
    SECRET_KEY = env("DJANGO_SECRET_KEY", default="django-insecure-local-development-only")
else:
    SECRET_KEY = env("DJANGO_SECRET_KEY")
# Old keys, still accepted for sessions and signatures while the key is being
# rotated (docs/deployment.md)
SECRET_KEY_FALLBACKS = env.list("DJANGO_SECRET_KEY_FALLBACKS", default=[])

ALLOWED_HOSTS = env.list("DJANGO_ALLOWED_HOSTS", default=[])

# Only when the site is reached under more than one origin. Normally empty: the
# app and the API share one origin.
CSRF_TRUSTED_ORIGINS = env.list("DJANGO_CSRF_TRUSTED_ORIGINS", default=[])

INTERNAL_IPS = ["127.0.0.1"]

# Application definition

INSTALLED_APPS = [
    # Django's admin, with a login form that shares the API login's rate limit
    "openladder.apps.OpenLadderAdminConfig",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    # Before staticfiles, so runserver leaves /static/ to WhiteNoise, as in production
    "whitenoise.runserver_nostatic",
    "django.contrib.staticfiles",
    # Serves the API docs' assets locally instead of from a CDN
    "ninja",
    "matchmaking",
]

MIDDLEWARE = [
    # First: /healthz answers before anything checks the host or redirects to
    # HTTPS, so a container's own healthcheck needs neither
    "openladder.health.HealthCheckMiddleware",
    "django.middleware.security.SecurityMiddleware",
    # Right after SecurityMiddleware: files get its headers and skip the rest of the stack
    "whitenoise.middleware.WhiteNoiseMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]

# Debug toolbar is a dev dependency, so only enable it when it is installed
DEBUG_TOOLBAR = DEBUG and find_spec("debug_toolbar") is not None
if DEBUG_TOOLBAR:
    INSTALLED_APPS.append("debug_toolbar")
    # Right after the health check
    MIDDLEWARE.insert(1, "debug_toolbar.middleware.DebugToolbarMiddleware")

ROOT_URLCONF = "openladder.urls"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        # The admin's and the API docs' templates come from their apps
        "DIRS": [],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.debug",
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
            ],
        },
    },
]

WSGI_APPLICATION = "openladder.wsgi.application"
# For tooling: uvicorn is given the path itself
ASGI_APPLICATION = "openladder.asgi.application"


# Database
# https://docs.djangoproject.com/en/6.1/ref/settings/#databases

DATABASES = {
    "default": env.db("DATABASE_URL", default=f"sqlite:///{BASE_DIR / 'db.sqlite3'}"),
}

if DATABASES["default"]["ENGINE"] == "django.db.backends.sqlite3":
    # Take the write lock when a transaction starts, so concurrent transactions
    # wait for each other instead of failing with "database is locked".
    # SQLite has no row locks: select_for_update() does nothing there.
    DATABASES["default"].setdefault("OPTIONS", {})["transaction_mode"] = "IMMEDIATE"

if DATABASES["default"]["ENGINE"] == "django.db.backends.postgresql":
    # Under ASGI every request runs in a thread with its own connection: pool
    # them (Django's pool, with psycopg_pool), at most 10 per process
    DATABASES["default"]["CONN_MAX_AGE"] = 0
    # The pool checks each connection before handing it out, so that the
    # connections PostgreSQL closed when it restarted don't fail requests
    DATABASES["default"]["CONN_HEALTH_CHECKS"] = True
    DATABASES["default"].setdefault("OPTIONS", {})["pool"] = {
        "min_size": 1,
        "max_size": 10,
        "timeout": 10,
    }


# Password validation
# https://docs.djangoproject.com/en/6.1/ref/settings/#auth-password-validators

AUTH_PASSWORD_VALIDATORS = [
    {
        "NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator",
    },
    {
        "NAME": "django.contrib.auth.password_validation.MinimumLengthValidator",
    },
    {
        "NAME": "django.contrib.auth.password_validation.CommonPasswordValidator",
    },
    {
        "NAME": "django.contrib.auth.password_validation.NumericPasswordValidator",
    },
    {
        "NAME": "matchmaking.validators.CustomPasswordValidator",
    },
]


# Internationalization
# https://docs.djangoproject.com/en/6.1/topics/i18n/

LANGUAGE_CODE = "en-us"

TIME_ZONE = "UTC"

USE_I18N = True

USE_TZ = True


# Static files (CSS, JavaScript, Images)
# https://docs.djangoproject.com/en/6.1/howto/static-files/

STATIC_URL = "static/"
# `collectstatic` fills it; WhiteNoise serves it at STATIC_URL
STATIC_ROOT = BASE_DIR / "static"
STORAGES = {
    "default": {"BACKEND": "django.core.files.storage.FileSystemStorage"},
    # gzip and brotli copies at collectstatic time; no hashed names, so tests need no collectstatic
    "staticfiles": {"BACKEND": "whitenoise.storage.CompressedStaticFilesStorage"},
}

# The SvelteKit build (`pnpm --dir frontend build`). WhiteNoise serves its files
# from the site root; openladder.spa answers the app's own routes with its 200.html.
SPA_ROOT = BASE_DIR / "frontend" / "build"
WHITENOISE_ROOT = SPA_ROOT
# Vite content-hashes these names: cache them forever
WHITENOISE_IMMUTABLE_FILE_TEST = r"^/_app/immutable/"
WHITENOISE_ADD_HEADERS_FUNCTION = add_headers


# HTTPS
# https://docs.djangoproject.com/en/6.1/topics/security/#ssl-https

# Behind a TLS proxy every request is HTTPS (uvicorn applies a trusted proxy's
# X-Forwarded-Proto; docs/deployment.md). Turn off only to try a production
# build on http://localhost.
HTTPS = env.bool("DJANGO_HTTPS", default=not DEBUG)
if HTTPS:
    SECURE_SSL_REDIRECT = True
    SESSION_COOKIE_SECURE = CSRF_COOKIE_SECURE = True
    SECURE_HSTS_SECONDS = env.int("DJANGO_HSTS_SECONDS", default=60 * 60 * 24 * 365)
# includeSubDomains and preload are the domain owner's call (OpenLadder may run
# on a subdomain of a site that serves plain HTTP elsewhere), so they stay off
# and their reminders are silenced
SILENCED_SYSTEM_CHECKS = ["security.W005", "security.W021"]
# Django's defaults, kept on purpose: the session cookie is HttpOnly; the CSRF
# cookie isn't, and isn't kept in the session either, because the app reads
# it; both cookies are SameSite=Lax. X-Frame-Options is DENY, and nosniff, the
# same-origin Referrer-Policy and the same-origin Cross-Origin-Opener-Policy
# are on.


# Clients and rate limits

# uvicorn puts the client's address from a trusted proxy's X-Forwarded-For into
# REMOTE_ADDR (its FORWARDED_ALLOW_IPS; docs/deployment.md). Never trust the
# header itself, which clients can set: Ninja would otherwise use all of it to
# tell clients apart.
NINJA_NUM_PROXIES = 0

# Per client address, for POST /api/v1/auth/login (and the admin's login form)
# and POST /api/v1/auth/register (matchmaking/api/throttling.py). Generous,
# because players on one network (a LAN event, say) share one address.
THROTTLE_RATES = {
    "login": env("OPENLADDER_THROTTLE_LOGIN", default="30/minute"),
    "register": env("OPENLADDER_THROTTLE_REGISTER", default="60/hour"),
}

# Redis keeps the rate limits' counters, which every process then shares, and
# carries live updates between processes (below). It is never required:
# without it each process counts on its own and the app polls, and while it is
# down the rate limits let every request through (matchmaking/api/throttling.py).
REDIS_URL = env("REDIS_URL", default=None)
if REDIS_URL:
    CACHES = {
        "default": {
            "BACKEND": "django.core.cache.backends.redis.RedisCache",
            "LOCATION": REDIS_URL,
            "KEY_PREFIX": "openladder",
            # Django sets no timeouts: without these, an unreachable Redis would
            # hold up a login for the system's TCP connect timeout. redis-py
            # doesn't retry here, so a dead Redis costs at most a second.
            "OPTIONS": {"socket_connect_timeout": 1, "socket_timeout": 1},
        }
    }

# Live updates (matchmaking.live, docs/live-updates.md) go through Redis, which
# carries the matchmaker's "match found" from its own process to the app
# server's sockets. Without Redis they are off, and the app polls as usual.
if REDIS_URL:
    CHANNEL_LAYERS = {
        "default": {
            "BACKEND": "channels_redis.core.RedisChannelLayer",
            "CONFIG": {
                "hosts": [{"address": REDIS_URL, "socket_connect_timeout": 2}],
                # So that a Redis can be shared with other apps
                "prefix": "openladder:asgi",
            },
        }
    }
else:
    # Publishing does nothing, and sockets close with 4503
    CHANNEL_LAYERS = {}
# Seconds between the server's pings on each socket
LIVE_PING_INTERVAL = 25.0
# Seconds before a socket is asked to reconnect, which checks its session again
LIVE_MAX_AGE = 3600


# Logging, to stdout only: the process manager or Docker collects it

LOG_LEVEL = env("DJANGO_LOG_LEVEL", default="INFO")
LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "formatters": {"plain": {"format": "{asctime} {levelname} {name} {message}", "style": "{"}},
    "handlers": {
        "console": {"class": "logging.StreamHandler", "formatter": "plain"},
        "null": {"class": "logging.NullHandler"},
    },
    "root": {"handlers": ["console"], "level": "WARNING"},
    "loggers": {
        # A WARNING line for each 4xx response, an ERROR with the traceback for
        # each 5xx. Nothing is e-mailed: there is no mail setup.
        "django": {"handlers": ["console"], "level": "INFO", "propagate": False},
        # Scanners trying other host names
        "django.security.DisallowedHost": {"handlers": ["null"], "propagate": False},
        "matchmaking": {"handlers": ["console"], "level": LOG_LEVEL, "propagate": False},
        "openladder": {"handlers": ["console"], "level": LOG_LEVEL, "propagate": False},
    },
}

# Default primary key field type
# https://docs.djangoproject.com/en/6.1/ref/settings/#default-auto-field

DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"
