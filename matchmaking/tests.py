from django.contrib.auth import get_user_model
from django.test import TestCase

User = get_user_model()
from http import HTTPStatus

from matchmaking.models import Game, Queue


class ApiViewsTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(username="testuser", password="Test-password-1")
        self.client.login(username="testuser", password="Test-password-1")
        self.game = Game.objects.create(game_name="testgame")
        self.queue = Queue.objects.create(
            queue_name="testqueue", game=self.game, match_format="1,1"
        )

    def assertNotQueueing(self, res):
        self.assertEqual(res["is_queueing"], False)
        self.assertIs(res["ticket"], None)
        self.assertIs(res["queueing_time"], None)
        self.assertIs(res["queue_full_name"], None)
        self.assertEqual(res["status"], "not_searching")

    def assertQueueing(self, res):
        self.assertEqual(res["is_queueing"], True)
        self.assertLessEqual(res["queueing_time"], 1)
        self.assertEqual(res["queue_full_name"], f"{self.game.game_name} {self.queue.queue_name}")
        self.assertEqual(res["status"], "searching")

    def test_get_queue_data_default(self):
        response = self.client.get("/api/mm/get_queue_data/")
        self.assertNotQueueing(response.json())

    def test_get_queue_data_queueing(self):
        response = self.client.post(
            "/api/mm/start_queueing/", data={"queue_id": self.queue.queue_id}
        )
        self.assertEqual(response.status_code, HTTPStatus.OK)
        response = self.client.get("/api/mm/get_queue_data/")
        self.assertQueueing(response.json())

    def test_get_queue_data_stop_queueing(self):
        response = self.client.post(
            "/api/mm/start_queueing/", data={"queue_id": self.queue.queue_id}
        )
        self.assertEqual(response.status_code, HTTPStatus.OK)
        response = self.client.post("/api/mm/stop_queueing/")
        self.assertEqual(response.status_code, HTTPStatus.OK)
        response = self.client.get("/api/mm/get_queue_data/")
        self.assertNotQueueing(response.json())
