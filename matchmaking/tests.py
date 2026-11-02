from datetime import timedelta
from http import HTTPStatus
from unittest import mock

from django.contrib.auth import get_user_model
from django.contrib.staticfiles import finders
from django.test import Client, TestCase
from django.utils import timezone

from matchmaking import matchmaker
from matchmaking import utility as util
from matchmaking.api.testing import make_match, make_queue, make_user
from matchmaking.models import Game, Icon, Match, Queue, Rating, Score
from matchmaking.ratings import DEFAULT_MU, DEFAULT_SIGMA

User = get_user_model()


class ApiViewsTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(username="testuser", password="Test-password-1")
        self.client.login(username="testuser", password="Test-password-1")
        self.game = Game.objects.create(game_name="testgame")
        self.queue = Queue.objects.create(
            queue_name="testqueue", game=self.game, match_format=[1, 1]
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


class OldMatchTestCase(TestCase):
    """The old match room's pages and endpoints, which follow `matchmaking.scoring`'s rules."""

    @classmethod
    def setUpTestData(cls):
        cls.singles = make_queue("Tennis", "Singles", [1, 1])
        cls.doubles = make_queue("Tennis", "Doubles", [2, 2])
        cls.alice, cls.bob = make_user("alice"), make_user("bob")
        cls.carol, cls.dave = make_user("carol"), make_user("dave")
        cls.eve = make_user("eve")  # in no match

    def setUp(self):
        self.client.force_login(self.alice)

    def client_for(self, user) -> Client:
        client = Client()
        client.force_login(user)
        return client

    def post(self, endpoint: str, user=None, **data):
        client = self.client if user is None else self.client_for(user)
        return client.post(f"/api/mm/{endpoint}/", data)

    def singles_match(self, **kwargs) -> Match:
        """Alice (team 0) against Bob (team 1)."""
        return make_match(self.singles, [[self.alice], [self.bob]], **kwargs)

    def doubles_match(self, **kwargs) -> Match:
        """Alice and Bob (team 0) against Carol and Dave (team 1)."""
        return make_match(self.doubles, [[self.alice, self.bob], [self.carol, self.dave]], **kwargs)

    def backwards_match(self) -> Match:
        """A doubles match whose rows are written last team first, each in reverse join order."""
        match = Match.objects.create(queue=self.doubles, timestamp=timezone.now())
        for user, team in [(self.dave, 1), (self.carol, 1), (self.bob, 0), (self.alice, 0)]:
            Rating.objects.get_or_create(
                user=user,
                game=self.doubles.game,
                defaults={"mu": DEFAULT_MU, "sigma": DEFAULT_SIGMA},
            )
            Score.objects.create(match=match, user=user, team=team, team_name=f"Team {team}")
        return match

    def stored(self, match: Match) -> list[tuple]:
        """Each player's row: (username, team, team name, score, confirmed), by `score_id`."""
        return [
            (score.user.username, score.team, score.team_name, score.score, score.score_confirmed)
            for score in Score.objects.filter(match=match).select_related("user").order_by("pk")
        ]

    def stored_match(self, match: Match) -> tuple:
        """The match's (has_concluded, concluded_at) and each player's (mu, sigma)."""
        match.refresh_from_db()
        ratings = Rating.objects.filter(game=match.queue.game).order_by("pk")
        return (
            match.has_concluded,
            match.concluded_at,
            [(rating.user_id, rating.mu, rating.sigma) for rating in ratings],
        )

    def match_data(self, match: Match, user=None) -> dict:
        response = self.post("get_match_data", user, match_id=match.pk)
        self.assertEqual(response.status_code, HTTPStatus.OK)
        return response.json()


class OldMatchReadTests(OldMatchTestCase):
    def test_match_data(self):
        match = self.singles_match(scores=[6, 3], confirmed=[self.alice])
        self.assertEqual(
            self.match_data(match, self.bob),
            {
                "teams": [
                    {
                        "users": [
                            {"user_id": self.alice.pk, "username": "alice", "first_name": ""}
                        ],
                        "match_id": match.pk,
                        "num": 0,
                        "name": "Team of alice",
                        "score": 6,
                    },
                    {
                        "users": [{"user_id": self.bob.pk, "username": "bob", "first_name": ""}],
                        "match_id": match.pk,
                        "num": 1,
                        "name": "Team of bob",
                        "score": 3,
                    },
                ],
                "has_concluded": False,
                "needs_confirmation": True,
            },
        )
        self.assertIs(self.match_data(match)["needs_confirmation"], False)

    def test_needs_confirmation(self):
        for kwargs, needs_confirmation in [
            ({}, False),
            ({"scores": [6, None]}, False),
            ({"scores": [6, 3]}, True),
            ({"scores": [6, 3], "confirmed": [self.alice]}, False),
            ({"scores": [6, 3], "confirmed": [self.alice, self.bob], "concluded": True}, False),
        ]:
            with self.subTest(**kwargs):
                body = self.match_data(self.singles_match(**kwargs))
                self.assertIs(body["needs_confirmation"], needs_confirmation)

    def test_teams_in_order(self):
        match = self.backwards_match()
        teams = self.match_data(match)["teams"]
        self.assertEqual(
            [(team["num"], [user["username"] for user in team["users"]]) for team in teams],
            [(0, ["bob", "alice"]), (1, ["dave", "carol"])],
        )

    def test_match_users(self):
        match = self.backwards_match()
        response = self.post("get_match_users", match_id=match.pk)
        self.assertEqual(response.status_code, HTTPStatus.OK)
        self.assertEqual(
            response.json(),
            [
                {"user_id": self.bob.pk, "username": "bob", "team": 0},
                {"user_id": self.alice.pk, "username": "alice", "team": 0},
                {"user_id": self.dave.pk, "username": "dave", "team": 1},
                {"user_id": self.carol.pk, "username": "carol", "team": 1},
            ],
        )

    def test_match_room(self):
        match = self.backwards_match()
        response = self.client_for(self.carol).get(f"/matchmaking/match/{match.pk}/")
        self.assertEqual(response.status_code, HTTPStatus.OK)
        self.assertEqual(response.context["match_id"], match.pk)
        self.assertEqual(response.context["user_team"], 1)
        self.assertEqual(
            [
                (team.num, [user.username for user in team.users])
                for team in response.context["teams"]
            ],
            [(0, ["bob", "alice"]), (1, ["dave", "carol"])],
        )

    def test_found_match(self):
        now = timezone.now()
        self.singles_match(created_at=now - timedelta(minutes=5))
        newest = self.doubles_match(created_at=now)
        self.singles_match(created_at=now + timedelta(minutes=5), scores=[1, 0], concluded=True)
        response = self.client.get("/matchmaking/found_match/")
        self.assertRedirects(
            response, f"/matchmaking/match/{newest.pk}", fetch_redirect_response=False
        )

    def test_no_found_match(self):
        self.singles_match(scores=[1, 0], concluded=True)
        response = self.client.get("/matchmaking/found_match/")
        self.assertRedirects(response, "/matchmaking/", fetch_redirect_response=False)


class OldMatchNotAPlayerTests(OldMatchTestCase):
    """Other users' matches look exactly like matches that don't exist."""

    def test_endpoints(self):
        eve = self.client_for(self.eve)
        matches = [
            self.singles_match(),
            self.singles_match(scores=[6, 3], confirmed=[self.alice]),
            self.singles_match(scores=[6, 3], confirmed=[self.alice, self.bob], concluded=True),
        ]
        before = [(self.stored(match), self.stored_match(match)) for match in matches]
        requests = [
            ("get_match_users", {}),
            ("get_match_data", {}),
            ("set_match_team_name", {"team_name": "Eve's"}),
            ("set_match_score", {"team_num": 0, "score": 1}),
            ("set_score_confirmed", {"correct": "true"}),
            ("set_score_confirmed", {"correct": "false"}),
        ]
        for endpoint, data in requests:
            for match_id in [match.pk for match in matches] + [999]:
                with self.subTest(endpoint=endpoint, data=data, match_id=match_id):
                    response = eve.post(f"/api/mm/{endpoint}/", {"match_id": match_id, **data})
                    self.assertEqual(response.status_code, HTTPStatus.NOT_FOUND)
        self.assertEqual(
            [(self.stored(match), self.stored_match(match)) for match in matches], before
        )

    def test_match_room(self):
        eve = self.client_for(self.eve)
        match = self.singles_match()
        for match_id in (match.pk, 999):
            with self.subTest(match_id=match_id):
                response = eve.get(f"/matchmaking/match/{match_id}/")
                self.assertEqual(response.status_code, HTTPStatus.NOT_FOUND)

    def test_match_id_not_an_integer(self):
        for endpoint in ("get_match_users", "get_match_data"):
            with self.subTest(endpoint=endpoint):
                response = self.post(endpoint, match_id="abc")
                self.assertEqual(response.status_code, HTTPStatus.BAD_REQUEST)


class OldRenameTests(OldMatchTestCase):
    def test_rename(self):
        match = self.doubles_match()
        response = self.post("set_match_team_name", self.bob, match_id=match.pk, team_name="Aces")
        self.assertEqual(response.status_code, HTTPStatus.OK)
        self.assertEqual(
            [(username, team_name) for username, _, team_name, _, _ in self.stored(match)],
            [
                ("alice", "Aces"),
                ("bob", "Aces"),
                ("carol", "Team of carol"),
                ("dave", "Team of carol"),
            ],
        )

    def test_concluded(self):
        match = self.singles_match(scores=[6, 3], confirmed=[self.alice, self.bob], concluded=True)
        before = self.stored(match)
        response = self.post("set_match_team_name", match_id=match.pk, team_name="Aces")
        self.assertEqual(response.status_code, HTTPStatus.CONFLICT)
        self.assertEqual(self.stored(match), before)

    def test_invalid_name(self):
        match = self.singles_match()
        before = self.stored(match)
        for name in ("", "   ", "x" * 101):
            with self.subTest(name=name):
                response = self.post("set_match_team_name", match_id=match.pk, team_name=name)
                self.assertEqual(response.status_code, HTTPStatus.BAD_REQUEST)
        self.assertEqual(self.stored(match), before)


class OldReportTests(OldMatchTestCase):
    def report(self, match: Match, team: int, score, user=None):
        return self.post("set_match_score", user, match_id=match.pk, team_num=team, score=score)

    def test_one_team_at_a_time(self):
        # The old match room sends one request per team
        match = self.singles_match()
        for team, score in [(0, 6), (1, 3)]:
            self.assertEqual(self.report(match, team, score).status_code, HTTPStatus.OK)
        self.assertEqual(
            self.stored(match),
            [("alice", 0, "Team of alice", 6, True), ("bob", 1, "Team of bob", 3, False)],
        )
        self.assertIs(self.match_data(match, self.bob)["needs_confirmation"], True)

    def test_reporters_mix_a_result(self):
        # Alice and Bob each report one team: whoever reported first is asked
        # to confirm the mixed result
        match = self.singles_match()
        self.assertEqual(self.report(match, 0, 6).status_code, HTTPStatus.OK)
        self.assertEqual(self.report(match, 1, 6, self.bob).status_code, HTTPStatus.OK)
        self.assertEqual(
            self.stored(match),
            [("alice", 0, "Team of alice", 6, False), ("bob", 1, "Team of bob", 6, True)],
        )
        self.assertIs(self.match_data(match)["needs_confirmation"], True)
        self.assertIs(self.match_data(match, self.bob)["needs_confirmation"], False)

    def test_resets_confirmations(self):
        match = self.doubles_match(scores=[None, 3], confirmed=[self.carol, self.dave])
        self.assertEqual(self.report(match, 0, 6).status_code, HTTPStatus.OK)
        self.assertEqual(
            [(username, confirmed) for username, _, _, _, confirmed in self.stored(match)],
            [("alice", True), ("bob", False), ("carol", False), ("dave", False)],
        )

    def test_already_reported(self):
        match = self.singles_match(scores=[6, None], confirmed=[self.bob])
        before = self.stored(match)
        response = self.report(match, 0, 3)
        self.assertEqual(response.status_code, HTTPStatus.CONFLICT)
        self.assertEqual(self.stored(match), before)

    def test_concluded(self):
        match = self.singles_match(scores=[6, 3], confirmed=[self.alice, self.bob], concluded=True)
        Score.objects.filter(match=match, team=1).update(score=None)
        before = self.stored(match)
        self.assertEqual(self.report(match, 1, 3).status_code, HTTPStatus.CONFLICT)
        self.assertEqual(self.stored(match), before)

    def test_no_such_team(self):
        match = self.singles_match()
        before = self.stored(match)
        self.assertEqual(self.report(match, 2, 6).status_code, HTTPStatus.NOT_FOUND)
        self.assertEqual(self.stored(match), before)

    def test_invalid(self):
        match = self.singles_match()
        before = self.stored(match)
        for team, score in [(0, -1), (0, 2**31), (0, "six"), (-1, 6), ("one", 6)]:
            with self.subTest(team=team, score=score):
                self.assertEqual(
                    self.report(match, team, score).status_code, HTTPStatus.BAD_REQUEST
                )
        self.assertEqual(self.stored(match), before)


class OldConfirmTests(OldMatchTestCase):
    def confirm(self, match: Match, user=None, correct="true"):
        return self.post("set_score_confirmed", user, match_id=match.pk, correct=correct)

    def test_last_confirmation_concludes(self):
        match = self.singles_match(scores=[6, 3], confirmed=[self.alice])
        now = timezone.now()
        with mock.patch("django.utils.timezone.now", return_value=now):
            self.assertEqual(self.confirm(match, self.bob).status_code, HTTPStatus.OK)
        match.refresh_from_db()
        self.assertEqual((match.has_concluded, match.concluded_at), (True, now))
        self.assertGreater(Rating.objects.get(user=self.alice).mu, DEFAULT_MU)
        self.assertLess(Rating.objects.get(user=self.bob).mu, DEFAULT_MU)
        body = self.match_data(match)
        self.assertEqual((body["has_concluded"], body["needs_confirmation"]), (True, False))

    def test_after_conclusion(self):
        match = self.singles_match(scores=[6, 3], confirmed=[self.alice])
        with mock.patch.object(
            matchmaker, "update_ratings", wraps=matchmaker.update_ratings
        ) as update_ratings:
            self.assertEqual(self.confirm(match, self.bob).status_code, HTTPStatus.OK)
            after = (self.stored(match), self.stored_match(match))
            # Confirming again changes nothing
            for user in (self.alice, self.bob):
                self.assertEqual(self.confirm(match, user).status_code, HTTPStatus.OK)
            # A finished match is never wiped
            self.assertEqual(self.confirm(match, correct="false").status_code, HTTPStatus.CONFLICT)
        update_ratings.assert_called_once()
        self.assertEqual((self.stored(match), self.stored_match(match)), after)

    def test_scores_not_reported(self):
        for scores in ([None, None], [6, None]):
            with self.subTest(scores=scores):
                match = self.singles_match(scores=scores, confirmed=[self.alice])
                before = (self.stored(match), self.stored_match(match))
                self.assertEqual(self.confirm(match, self.bob).status_code, HTTPStatus.CONFLICT)
                self.assertEqual((self.stored(match), self.stored_match(match)), before)

    def test_reject(self):
        match = self.doubles_match(scores=[6, 3], confirmed=[self.alice, self.carol])
        self.assertEqual(self.confirm(match, self.dave, correct="false").status_code, HTTPStatus.OK)
        self.assertEqual(
            [(score, confirmed) for _, _, _, score, confirmed in self.stored(match)],
            [(None, False)] * 4,
        )
        self.assertIs(self.stored_match(match)[0], False)

    def test_reject_partial_report(self):
        match = self.singles_match(scores=[6, None], confirmed=[self.alice])
        self.assertEqual(self.confirm(match, self.bob, correct="false").status_code, HTTPStatus.OK)
        self.assertEqual(
            [(score, confirmed) for _, _, _, score, confirmed in self.stored(match)],
            [(None, False)] * 2,
        )


PING_PONG_IMAGE = "/static/img/Utility/white/ping_pong_white.png"
PERSON_IMAGE = "/static/img/Utility/white/person_white.svg"
GROUP_IMAGE = "/static/img/Utility/white/group_white.svg"


class OldIconTests(TestCase):
    """The old pages show the image for each game's and queue's icon key."""

    def test_get_icon(self):
        for row, expected in [
            (Game(icon=Icon.PING_PONG), (True, PING_PONG_IMAGE)),
            (Queue(icon=Icon.PERSON), (True, PERSON_IMAGE)),
            (Queue(icon=Icon.GROUP), (True, GROUP_IMAGE)),
            (Game(), (False, "")),
            (Queue(), (False, "")),
            # A key that is no longer a choice shows nothing rather than failing
            (Game(icon="golf"), (False, "")),
        ]:
            with self.subTest(row=type(row).__name__, icon=row.icon):
                self.assertEqual(util.get_icon(row), expected)

    def test_every_key_has_an_image(self):
        for icon in Icon:
            with self.subTest(icon=icon):
                self.assertIsNotNone(finders.find(util.ICON_IMAGES[icon]))

    def test_pages(self):
        user = make_user("alice")
        self.client.force_login(user)
        tennis = Game.objects.create(game_name="Tennis", icon=Icon.PING_PONG)
        Queue.objects.create(
            game=tennis, queue_name="Singles", match_format=[1, 1], icon=Icon.PERSON
        )
        Queue.objects.create(game=tennis, queue_name="Doubles", match_format=[2, 2])
        Game.objects.create(game_name="Chess")

        # Chess and Doubles have no icon
        for url in ("/matchmaking/games/", "/stats/"):
            with self.subTest(url=url):
                response = self.client.get(url)
                self.assertContains(response, "Chess")
                self.assertContains(response, f'<img src="{PING_PONG_IMAGE}"', count=1)

        response = self.client.get(f"/matchmaking/{tennis.pk}/")
        self.assertContains(response, "Doubles")
        self.assertContains(response, f'<img src="{PERSON_IMAGE}"', count=1)
        self.assertNotContains(response, GROUP_IMAGE)
