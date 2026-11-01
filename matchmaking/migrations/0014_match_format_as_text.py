"""
The first of three migrations that store match formats as lists of team
sizes, such as [2, 2], instead of strings such as "2,2": a queue's
`match_format` and a handicap's `team_sizes`.

This one makes the columns text, which can hold the lists' JSON while 0015
converts the data; 0016 makes them JSON. They are separate migrations, so
each runs in its own transaction: PostgreSQL can't alter a table in the
transaction that updated its rows.
"""

from django.db import migrations, models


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
    ]
