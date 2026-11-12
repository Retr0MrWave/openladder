"""
Deploy checks (`manage.py check --deploy`) for the files a production server
serves. Only with --deploy: tests and `migrate` run without them.

matchmaking's AppConfig.ready() imports this module, which registers the checks.
"""

from pathlib import Path

from django.conf import settings
from django.core.checks import Error, Tags, register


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
