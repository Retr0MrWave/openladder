"""
Gives the rows the old icon lookup knew by id the same icons as keys, so
existing databases keep them: game 1, and its queues 1 and 2. Rows that
already have an icon keep it. Backwards, nothing is undone: 0017 drops the
columns.
"""

from django.db import migrations

# The old lookup: (game id, queue id or None for the game itself) -> key
OLD_ICONS = {(1, None): "ping_pong", (1, 1): "person", (1, 2): "group"}


def icons_from_ids(apps, schema_editor):
    games = apps.get_model("matchmaking", "Game").objects
    queues = apps.get_model("matchmaking", "Queue").objects
    for (game_id, queue_id), icon in OLD_ICONS.items():
        if queue_id is None:
            rows = games.filter(pk=game_id)
        else:
            rows = queues.filter(pk=queue_id, game_id=game_id)
        rows.filter(icon="").update(icon=icon)


class Migration(migrations.Migration):
    dependencies = [
        ("matchmaking", "0017_game_icon_queue_icon"),
    ]

    operations = [
        migrations.RunPython(icons_from_ids, migrations.RunPython.noop),
    ]
