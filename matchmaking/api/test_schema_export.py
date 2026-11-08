import json
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory

from django.core.management import CommandError, call_command
from django.test import SimpleTestCase, override_settings

from matchmaking.management.commands.export_api_schema import OUTPUT, schema_json


def test_committed_openapi_schema_is_current():
    assert OUTPUT.read_text(encoding="utf-8") == schema_json(), (
        "The API changed. Run `pnpm --dir frontend api:gen` (or `uv run manage.py export_api_schema` "
        "and `pnpm --dir frontend api:types`) and commit frontend/src/lib/api/generated/."
    )


class SchemaJsonTests(SimpleTestCase):
    def test_paths_include_the_mount_point(self):
        paths = json.loads(schema_json())["paths"]

        self.assertIn("/api/v1/games/{game_id}", paths)
        self.assertNotIn("/games/{game_id}", paths)

    def test_ends_with_one_newline(self):
        # The end-of-file hook would otherwise rewrite the committed file
        self.assertTrue(schema_json().endswith("}\n"))

    def test_keeps_declaration_order(self):
        # Sorted keys would reorder the generated TypeScript types alphabetically
        game = json.loads(schema_json())["components"]["schemas"]["GameOut"]

        self.assertEqual(
            list(game["properties"]),
            ["id", "name", "icon", "my_rating", "my_rating_provisional", "queues"],
        )

    def test_does_not_depend_on_debug(self):
        # Developers export in debug mode, and CI checks without it
        with override_settings(DEBUG=True):
            in_debug = schema_json()
        with override_settings(DEBUG=False):
            without_debug = schema_json()

        self.assertEqual(in_debug, without_debug)


class ExportCommandTests(SimpleTestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.output = Path(directory.name) / "nested" / "openapi.json"

    def run_command(self, *args: str) -> None:
        call_command("export_api_schema", *args, f"--output={self.output}", stdout=StringIO())

    def test_writes_the_schema_and_creates_directories(self):
        self.run_command()

        self.assertEqual(self.output.read_text(encoding="utf-8"), schema_json())

    def test_check_passes_for_a_current_file(self):
        self.run_command()

        self.run_command("--check")

    def test_check_fails_for_a_stale_file_and_leaves_it_alone(self):
        self.run_command()
        self.output.write_text("{}\n", encoding="utf-8")

        with self.assertRaisesRegex(CommandError, "out of date"):
            self.run_command("--check")

        self.assertEqual(self.output.read_text(encoding="utf-8"), "{}\n")

    def test_check_fails_for_a_missing_file_and_writes_nothing(self):
        with self.assertRaisesRegex(CommandError, "out of date"):
            self.run_command("--check")

        self.assertFalse(self.output.exists())
