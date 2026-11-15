from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.test import SimpleTestCase, TestCase
from django.utils import timezone

from matchmaking.api.testing import make_queue, make_user
from matchmaking.models import Game, Icon, Match, Queue, Score, Ticket
from matchmaking.validators import validate_match_format

VALID_FORMATS = [[1, 1], [2, 2], [1, 2], [1, 1, 1], [3, 2, 1]]
# Each with the code of the error it raises
INVALID_FORMATS = [
    ("2,2", "not_a_list"),
    ({"teams": [2, 2]}, "not_a_list"),
    (2, "not_a_list"),
    ([2], "too_few_teams"),
    ([0, 1], "invalid_team_size"),
    ([-1, 2], "invalid_team_size"),
    ([1.5, 1], "invalid_team_size"),
    ([2.0, 2], "invalid_team_size"),
    (["1", "1"], "invalid_team_size"),
    ([True, True], "invalid_team_size"),
    ([None, 1], "invalid_team_size"),
    ([[1], [1]], "invalid_team_size"),
]


class ValidateMatchFormatTests(SimpleTestCase):
    def test_valid(self):
        for value in VALID_FORMATS:
            with self.subTest(value=value):
                validate_match_format(value)

    def test_invalid(self):
        for value, code in INVALID_FORMATS:
            with self.subTest(value=value), self.assertRaises(ValidationError) as caught:
                validate_match_format(value)
            self.assertEqual(caught.exception.code, code)


class QueueTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.game = Game.objects.create(game_name="Tennis")

    def queue(self, match_format):
        return Queue(game=self.game, queue_name="Doubles", match_format=match_format)

    def test_valid_format(self):
        for value in VALID_FORMATS:
            with self.subTest(value=value):
                self.queue(value).full_clean()

    def test_invalid_format(self):
        for value, code in [*INVALID_FORMATS, ([], "blank"), (None, "null")]:
            with self.subTest(value=value), self.assertRaises(ValidationError) as caught:
                self.queue(value).full_clean()
            [error] = caught.exception.error_dict["match_format"]
            self.assertEqual(error.code, code)

    def test_format_is_stored_as_a_list(self):
        queue = Queue.objects.create(game=self.game, queue_name="Doubles", match_format=[2, 2])
        self.assertEqual(Queue.objects.get(pk=queue.pk).match_format, [2, 2])
        self.assertTrue(Queue.objects.filter(match_format=[2, 2]).exists())
        self.assertFalse(Queue.objects.filter(match_format=[1, 1]).exists())


class IconTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.game = Game.objects.create(game_name="Tennis")

    def rows(self, icon):
        return [
            Game(game_name="Tennis", icon=icon),
            Queue(game=self.game, queue_name="Doubles", match_format=[2, 2], icon=icon),
        ]

    def test_keys(self):
        self.assertEqual(Icon.values, ["ping_pong", "person", "group"])

    def test_valid(self):
        for icon in [*Icon.values, ""]:
            for row in self.rows(icon):
                with self.subTest(row=type(row).__name__, icon=icon):
                    row.full_clean()

    def test_no_icon_by_default(self):
        self.assertEqual(Game().icon, "")
        self.assertEqual(Queue().icon, "")

    def test_unknown_key(self):
        for row in self.rows("tennis"):
            with self.subTest(row=type(row).__name__), self.assertRaises(ValidationError) as caught:
                row.full_clean()
            [error] = caught.exception.error_dict["icon"]
            self.assertEqual(error.code, "invalid_choice")


class ScoreTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.match = Match.objects.create(queue=make_queue(), timestamp=timezone.now())
        cls.alice = make_user("alice")

    def test_no_team_name_by_default(self):
        score = Score.objects.create(match=self.match, user=self.alice, team=0)
        score.full_clean()
        self.assertEqual(Score.objects.get(pk=score.pk).team_name, "")

    def test_team_name_is_never_null(self):
        # A blank name is "", the one empty value
        with self.assertRaises(IntegrityError), transaction.atomic():
            Score.objects.create(match=self.match, user=self.alice, team=0, team_name=None)


class TicketTests(TestCase):
    def test_default_timestamps_are_aware(self):
        before = timezone.now()
        ticket = Ticket.objects.create(user=make_user("alice"), queue=make_queue())
        after = timezone.now()

        for field in ("timestamp", "upd_timestamp"):
            with self.subTest(field=field):
                value = getattr(ticket, field)
                self.assertTrue(timezone.is_aware(value), f"{field} is naive: {value!r}")
                self.assertLessEqual(before, value)
                self.assertLessEqual(value, after)
