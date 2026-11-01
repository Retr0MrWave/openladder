"""
The second of three migrations that store match formats as lists of team
sizes; see 0014. This one rewrites each format, such as "2,2", as its list's
JSON, such as "[2, 2]", and back.
"""

import json

from django.db import migrations

# The length of the columns before 0014
OLD_MAX_LENGTH = 15


def parse(value: str, row: str) -> str:
    """The JSON list of the team sizes in a string such as "2,2"."""
    try:
        return json.dumps([int(size) for size in value.split(",")])
    except ValueError:
        raise ValueError(
            f"{row} has the match format {value!r}, which isn't team sizes separated by "
            'commas, such as "2,2". Correct it and migrate again.'
        ) from None


def unparse(value: str, row: str) -> str:
    """The string such as "2,2" for the JSON list of team sizes in `value`."""
    sizes = json.loads(value)
    text = ",".join(str(size) for size in sizes) if isinstance(sizes, list) else None
    if text is None or len(text) > OLD_MAX_LENGTH:
        raise ValueError(
            f"{row} has the match format {value}, which doesn't fit the old column of up "
            f"to {OLD_MAX_LENGTH} characters. Correct it and migrate again."
        )
    return text


def convert(apps, function) -> None:
    for queue in apps.get_model("matchmaking", "Queue").objects.all():
        queue.match_format = function(queue.match_format, f"Queue {queue.pk} ({queue.queue_name})")
        queue.save(update_fields=["match_format"])
    for handicap in apps.get_model("matchmaking", "FormatHandicap").objects.all():
        handicap.team_sizes = function(handicap.team_sizes, f"Format handicap {handicap.pk}")
        handicap.save(update_fields=["team_sizes"])


def formats_to_lists(apps, schema_editor):
    convert(apps, parse)


def lists_to_formats(apps, schema_editor):
    convert(apps, unparse)


class Migration(migrations.Migration):
    dependencies = [
        ("matchmaking", "0014_match_format_as_text"),
    ]

    operations = [
        migrations.RunPython(formats_to_lists, lists_to_formats),
    ]
