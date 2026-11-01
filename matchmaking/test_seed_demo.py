from io import StringIO

from django.core.management import call_command
from django.test import TestCase

from matchmaking.models import Queue


class SeedDemoTests(TestCase):
    def seed(self) -> str:
        out = StringIO()
        call_command("seed_demo", stdout=out)
        return out.getvalue()

    def test_creates_valid_queues(self):
        output = self.seed()
        self.assertEqual(
            sorted(Queue.objects.values_list("game__game_name", "queue_name", "match_format")),
            [
                ("Tennis", "Doubles", [2, 2]),
                ("Tennis", "Singles", [1, 1]),
                ("TestGame", "1v2", [1, 2]),
                ("TestGame", "Multiplayer", [1, 1, 1]),
            ],
        )
        for queue in Queue.objects.all():
            with self.subTest(queue=queue):
                queue.full_clean()
        self.assertIn("Created queue Tennis Doubles (2,2)", output)

    def test_runs_again(self):
        self.seed()
        self.assertNotIn("Created queue", self.seed())
        self.assertEqual(Queue.objects.count(), 4)
