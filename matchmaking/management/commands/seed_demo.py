from django.core.management.base import BaseCommand

from matchmaking.models import Game, Queue

# Game name -> list of (queue name, match format)
DEMO_GAMES = {
    "Tennis": [("Singles", [1, 1]), ("Doubles", [2, 2])],
    "TestGame": [("Multiplayer", [1, 1, 1]), ("1v2", [1, 2])],
}


class Command(BaseCommand):
    help = "Creates demo games and queues for local development"

    def handle(self, *args, **options):
        for game_name, queues in DEMO_GAMES.items():
            game, _ = Game.objects.get_or_create(game_name=game_name)
            for queue_name, match_format in queues:
                _, created = Queue.objects.get_or_create(
                    game=game, queue_name=queue_name, defaults={"match_format": match_format}
                )
                if created:
                    sizes = ",".join(str(size) for size in match_format)
                    self.stdout.write(f"Created queue {game_name} {queue_name} ({sizes})")

        self.stdout.write(self.style.SUCCESS("Demo data is ready"))
