from django.core.management.base import BaseCommand

from matchmaking.models import Game, Icon, Queue

# Game name -> (icon, list of (queue name, match format, icon))
DEMO_GAMES = {
    "Tennis": (
        Icon.PING_PONG,
        [("Singles", [1, 1], Icon.PERSON), ("Doubles", [2, 2], Icon.GROUP)],
    ),
    # No icon, so the pages show a game without one
    "TestGame": (
        "",
        [("Multiplayer", [1, 1, 1], Icon.PERSON), ("1v2", [1, 2], Icon.GROUP)],
    ),
}


class Command(BaseCommand):
    help = "Creates demo games and queues for local development"

    def handle(self, *args, **options):
        for game_name, (game_icon, queues) in DEMO_GAMES.items():
            game, _ = Game.objects.get_or_create(game_name=game_name, defaults={"icon": game_icon})
            for queue_name, match_format, icon in queues:
                _, created = Queue.objects.get_or_create(
                    game=game,
                    queue_name=queue_name,
                    defaults={"match_format": match_format, "icon": icon},
                )
                if created:
                    sizes = ",".join(str(size) for size in match_format)
                    self.stdout.write(f"Created queue {game_name} {queue_name} ({sizes})")

        self.stdout.write(self.style.SUCCESS("Demo data is ready"))
