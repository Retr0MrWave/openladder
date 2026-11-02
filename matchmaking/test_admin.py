from http import HTTPStatus

from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.test import SimpleTestCase, TestCase

from matchmaking.api.testing import make_queue
from matchmaking.forms import MatchFormatField
from matchmaking.models import FormatHandicap, Game, Queue

User = get_user_model()

INVALID_INPUT = "Enter the team sizes as whole numbers separated by commas, e.g. 2,2."


class MatchFormatFieldTests(SimpleTestCase):
    def test_clean(self):
        field = MatchFormatField()
        for value, expected in [
            ("2,2", [2, 2]),
            (" 1 , 2 ", [1, 2]),
            ("1,1,1", [1, 1, 1]),
            ("0,-1", [0, -1]),  # the model field's validator rejects these
        ]:
            with self.subTest(value=value):
                self.assertEqual(field.clean(value), expected)

    def test_clean_invalid(self):
        field = MatchFormatField()
        for value, message in [
            ("", "This field is required."),
            ("  ", "This field is required."),
            ("2v2", INVALID_INPUT),
            ("2,,2", INVALID_INPUT),
            ("2,2,", INVALID_INPUT),
            ("2;2", INVALID_INPUT),
            ("[2, 2]", INVALID_INPUT),
            ("1.5,1", INVALID_INPUT),
        ]:
            with self.subTest(value=value), self.assertRaises(ValidationError) as caught:
                field.clean(value)
            self.assertEqual(caught.exception.messages, [message])

    def test_prepare_value(self):
        field = MatchFormatField()
        self.assertEqual(field.prepare_value([2, 2]), "2,2")
        self.assertEqual(field.prepare_value([1, 1, 1]), "1,1,1")
        # What the user typed is shown back as it is
        self.assertEqual(field.prepare_value("2v2"), "2v2")
        self.assertIsNone(field.prepare_value(None))

    def test_has_changed(self):
        field = MatchFormatField()
        self.assertFalse(field.has_changed([2, 2], "2, 2"))
        self.assertTrue(field.has_changed([2, 2], "1,1"))
        self.assertTrue(field.has_changed([2, 2], "2v2"))


class AdminTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.admin = User.objects.create_superuser("admin", password="Test-password-1")
        cls.queue = make_queue("TestGame", "1v2", [1, 2])
        cls.game = cls.queue.game
        cls.handicap = FormatHandicap.objects.create(
            game=cls.game, team_sizes=[1, 2], team_size=1, mu=3.5, sigma=7.0
        )

    def setUp(self):
        self.client.force_login(self.admin)

    def test_queue_format_is_typed_with_commas(self):
        url = f"/admin/matchmaking/queue/{self.queue.pk}/change/"
        response = self.client.get(url)
        self.assertContains(response, 'name="match_format" value="1,2"')

        response = self.client.post(
            url, {"game": self.game.pk, "queue_name": "1v1v1", "match_format": " 1, 1 ,1 "}
        )
        self.assertEqual(response.status_code, HTTPStatus.FOUND)
        self.queue.refresh_from_db()
        self.assertEqual(self.queue.match_format, [1, 1, 1])

    def test_add_queue(self):
        response = self.client.get("/admin/matchmaking/queue/add/")
        self.assertContains(response, 'name="match_format"')

        response = self.client.post(
            "/admin/matchmaking/queue/add/",
            {"game": self.game.pk, "queue_name": "Doubles", "match_format": "2,2"},
        )
        self.assertEqual(response.status_code, HTTPStatus.FOUND)
        self.assertEqual(Queue.objects.get(queue_name="Doubles").match_format, [2, 2])

    def test_invalid_queue_format(self):
        url = f"/admin/matchmaking/queue/{self.queue.pk}/change/"
        for value, message in [
            ("", "This field is required."),
            ("2v2", INVALID_INPUT),
            ("2", "A match needs at least two teams."),
            ("2,0", "Each team size must be a whole number of at least 1."),
            ("-1,2", "Each team size must be a whole number of at least 1."),
        ]:
            with self.subTest(value=value):
                response = self.client.post(
                    url, {"game": self.game.pk, "queue_name": "1v2", "match_format": value}
                )
                self.assertEqual(response.status_code, HTTPStatus.OK)
                self.assertEqual(
                    response.context["adminform"].form.errors, {"match_format": [message]}
                )
                if value:
                    # What was typed is shown again to be fixed
                    self.assertContains(response, f'name="match_format" value="{value}"')
                self.queue.refresh_from_db()
                self.assertEqual(self.queue.match_format, [1, 2])

    def test_lower_score_wins_is_editable(self):
        url = f"/admin/matchmaking/game/{self.game.pk}/change/"
        response = self.client.get(url)
        self.assertContains(response, 'name="lower_score_wins"')

        response = self.client.post(url, {"game_name": "Golf", "lower_score_wins": "on"})
        self.assertEqual(response.status_code, HTTPStatus.FOUND)
        self.game.refresh_from_db()
        self.assertTrue(self.game.lower_score_wins)

    def test_icons_are_editable(self):
        for url, data, row in [
            (f"/admin/matchmaking/game/{self.game.pk}/change/", {"game_name": "Golf"}, self.game),
            (
                f"/admin/matchmaking/queue/{self.queue.pk}/change/",
                {"game": self.game.pk, "queue_name": "1v2", "match_format": "1,2"},
                self.queue,
            ),
        ]:
            with self.subTest(model=type(row).__name__):
                response = self.client.get(url)
                self.assertContains(response, '<select name="icon"')
                self.assertContains(response, '<option value="ping_pong">Ping pong</option>')

                response = self.client.post(url, {**data, "icon": "group"})
                self.assertEqual(response.status_code, HTTPStatus.FOUND)
                row.refresh_from_db()
                self.assertEqual(row.icon, "group")

                # It can be removed again
                response = self.client.post(url, {**data, "icon": ""})
                self.assertEqual(response.status_code, HTTPStatus.FOUND)
                row.refresh_from_db()
                self.assertEqual(row.icon, "")

    def test_unknown_icon(self):
        url = f"/admin/matchmaking/game/{self.game.pk}/change/"
        response = self.client.post(url, {"game_name": "Golf", "icon": "golf"})
        self.assertEqual(response.status_code, HTTPStatus.OK)
        self.assertEqual(
            response.context["adminform"].form.errors,
            {"icon": ["Select a valid choice. golf is not one of the available choices."]},
        )

    def test_handicaps_are_read_only(self):
        response = self.client.get("/admin/matchmaking/formathandicap/")
        self.assertContains(response, "[1, 2]")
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
