"""
The last of three migrations that store match formats as lists of team
sizes; see 0014. The columns hold the lists' JSON, so they become JSON.
"""

from django.db import migrations, models

import matchmaking.validators


class Migration(migrations.Migration):
    dependencies = [
        ("matchmaking", "0015_match_format_to_lists"),
    ]

    operations = [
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
