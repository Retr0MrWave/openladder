from http import HTTPStatus

from django.contrib.auth import get_user_model
from django.test import TestCase

from matchmaking.api.testing import make_queue
from matchmaking.models import FormatHandicap, Game

User = get_user_model()


class AdminTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.admin = User.objects.create_superuser("admin", password="Test-password-1")
        cls.game = make_queue("TestGame", "1v2", "1,2").game
        cls.handicap = FormatHandicap.objects.create(
            game=cls.game, team_sizes="1,2", team_size=1, mu=3.5, sigma=7.0
        )

    def setUp(self):
        self.client.force_login(self.admin)

    def test_lower_score_wins_is_editable(self):
        url = f"/admin/matchmaking/game/{self.game.pk}/change/"
        response = self.client.get(url)
        self.assertContains(response, 'name="lower_score_wins"')

        response = self.client.post(url, {"game_name": "Golf", "lower_score_wins": "on"})
        self.assertEqual(response.status_code, HTTPStatus.FOUND)
        self.game.refresh_from_db()
        self.assertTrue(self.game.lower_score_wins)

    def test_handicaps_are_read_only(self):
        response = self.client.get("/admin/matchmaking/formathandicap/")
        self.assertContains(response, "1,2")
        self.assertNotContains(response, "/admin/matchmaking/formathandicap/add/")

        url = f"/admin/matchmaking/formathandicap/{self.handicap.pk}/change/"
        response = self.client.get(url)
        self.assertContains(response, "3.5")
        self.assertNotContains(response, 'name="mu"')

        response = self.client.post(url, {"mu": "30.0", "sigma": "1.0"})
        self.assertEqual(response.status_code, HTTPStatus.FORBIDDEN)
        self.handicap.refresh_from_db()
        self.assertEqual((self.handicap.mu, self.handicap.sigma), (3.5, 7.0))

        response = self.client.get("/admin/matchmaking/formathandicap/add/")
        self.assertEqual(response.status_code, HTTPStatus.FORBIDDEN)

    def test_game_with_a_handicap_can_be_deleted(self):
        response = self.client.post(
            f"/admin/matchmaking/game/{self.game.pk}/delete/", {"post": "yes"}
        )
        self.assertEqual(response.status_code, HTTPStatus.FOUND)
        self.assertFalse(Game.objects.filter(pk=self.game.pk).exists())
        self.assertFalse(FormatHandicap.objects.exists())
