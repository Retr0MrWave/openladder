"""
Write the /api/v1 OpenAPI schema that the frontend's typed client is generated from.

Ninja's own `export_openapi_schema` looks for an API at /api/ unless it's told otherwise,
ends the file without a newline (which the pre-commit hook then adds, so the file
would never match a fresh export) and has no check mode.
"""

import json
from pathlib import Path

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from ninja.responses import NinjaJSONEncoder

from matchmaking.api import api

OUTPUT = settings.BASE_DIR / "frontend" / "src" / "lib" / "api" / "generated" / "openapi.json"


def schema_json() -> str:
    """The schema as committed: 2-space indent, declaration order, a final newline."""
    schema = api.get_openapi_schema()
    return json.dumps(schema, cls=NinjaJSONEncoder, indent=2, ensure_ascii=False) + "\n"


class Command(BaseCommand):
    help = "Write the /api/v1 OpenAPI schema for the frontend's generated client."

    def add_arguments(self, parser):
        parser.add_argument("--output", type=Path, default=OUTPUT)
        parser.add_argument(
            "--check", action="store_true", help="fail if the file is out of date; write nothing"
        )

    def handle(self, *args, output: Path, check: bool, **options):
        expected = schema_json()
        if check:
            if not output.is_file() or output.read_text(encoding="utf-8") != expected:
                raise CommandError(f"{output} is out of date. Run `pnpm --dir frontend api:gen`.")
            return
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_text(expected, encoding="utf-8")
