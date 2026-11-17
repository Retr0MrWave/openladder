"""
Deploy checks (`manage.py check --deploy`) for the files a production server
serves and the services it uses. Only with --deploy: tests and `migrate` run
without them.

matchmaking's AppConfig.ready() imports this module, which registers the checks.
"""

from pathlib import Path

from django.conf import settings
from django.core.checks import Error, Tags, Warning, register


@register(Tags.staticfiles, deploy=True)
def check_spa_build(app_configs, **kwargs) -> list[Error]:
    page = Path(settings.SPA_ROOT) / "200.html"
    if page.is_file():
        return []
    return [
        Error(
            f"The frontend isn't built: {page} is missing.",
            hint="Run `pnpm --dir frontend build`, then restart the app server.",
            id="openladder.E001",
        )
    ]


@register(Tags.staticfiles, deploy=True)
def check_static_root(app_configs, **kwargs) -> list[Error]:
    root = Path(settings.STATIC_ROOT)
    if root.is_dir() and any(root.iterdir()):
        return []
    return [
        Error(
            f"STATIC_ROOT ({root}) is missing or empty.",
            hint="Run `manage.py collectstatic`.",
            id="openladder.E002",
        )
    ]


@register(Tags.caches, deploy=True)
def check_redis(app_configs, **kwargs) -> list[Warning]:
    # A warning, not an error: a single server without Redis works
    if settings.DEBUG or getattr(settings, "REDIS_URL", None):
        return []
    return [
        Warning(
            "REDIS_URL isn't set, so each process counts the login and registration "
            "rate limits on its own.",
            hint="Run Redis and set REDIS_URL, e.g. redis://127.0.0.1:6379/0 "
            "(docs/deployment.md). The Docker Compose setup does this for you.",
            id="openladder.W010",
        )
    ]
