"""
Store match formats as lists of team sizes, such as [2, 2], instead of strings
such as "2,2": a queue's `match_format` and a handicap's `team_sizes`.

The columns become text first, which can hold the lists' JSON while the data
is converted, and then JSON. Migrating backwards turns the lists back into
strings.
"""

import json

from django.db import migrations, models

import matchmaking.validators

# The length of the old columns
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


def formats_to_lists(apps, schema_editor):
    for queue in apps.get_model("matchmaking", "Queue").objects.all():
        queue.match_format = parse(queue.match_format, f"Queue {queue.pk} ({queue.queue_name})")
        queue.save(update_fields=["match_format"])
    for handicap in apps.get_model("matchmaking", "FormatHandicap").objects.all():
        handicap.team_sizes = parse(handicap.team_sizes, f"Format handicap {handicap.pk}")
        handicap.save(update_fields=["team_sizes"])


def lists_to_formats(apps, schema_editor):
    for queue in apps.get_model("matchmaking", "Queue").objects.all():
        queue.match_format = unparse(queue.match_format, f"Queue {queue.pk} ({queue.queue_name})")
        queue.save(update_fields=["match_format"])
    for handicap in apps.get_model("matchmaking", "FormatHandicap").objects.all():
        handicap.team_sizes = unparse(handicap.team_sizes, f"Format handicap {handicap.pk}")
        handicap.save(update_fields=["team_sizes"])


class Migration(migrations.Migration):
    dependencies = [
        ("matchmaking", "0013_remove_placeholder_columns"),
    ]

    operations = [
        migrations.AlterField(
            model_name="queue",
            name="match_format",
            field=models.TextField(),
        ),
        migrations.AlterField(
            model_name="formathandicap",
            name="team_sizes",
            field=models.TextField(),
        ),
        migrations.RunPython(formats_to_lists, lists_to_formats),
        migrations.AlterField(
            model_name="queue",
            name="match_format",
            field=models.JSONField(
                help_text="Each team's size, e.g. [2, 2] for two teams of two.",
                validators=[matchmaking.validators.validate_match_format],
            ),
        ),
        migrations.AlterField(
            model_name="formathandicap",
            name="team_sizes",
            field=models.JSONField(),
        ),
    ]
