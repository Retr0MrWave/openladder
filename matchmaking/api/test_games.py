from http import HTTPStatus

from django.core.management.color import no_style
from django.db import connection
from django.test import TestCase

from matchmaking.api import api
from matchmaking.api.testing import csrf_client, make_user
from matchmaking.models import Game, Icon, Queue, Rating
from matchmaking.ratings import DEFAULT_MU, DEFAULT_SIGMA

UNAUTHORIZED = {"code": "unauthorized", "detail": "Unauthorized"}
NOT_FOUND = {"code": "not_found", "detail": "Not Found"}

# The session and the user, which the middleware loads for every request. Query
# budgets don't count them.
MIDDLEWARE_QUERIES = 2


class GamesTestCase(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.tennis = Game.objects.create(game_id=1, game_name="Tennis", icon=Icon.PING_PONG)
        cls.singles = Queue.objects.create(
            queue_id=1, game=cls.tennis, queue_name="Singles", match_format=[1, 1], icon=Icon.PERSON
        )
        cls.doubles = Queue.objects.create(
            queue_id=2, game=cls.tennis, queue_name="Doubles", match_format=[2, 2], icon=Icon.GROUP
        )
        cls.chess = Game.objects.create(game_id=2, game_name="Chess")
        cls.blitz = Queue.objects.create(
            queue_id=4, game=cls.chess, queue_name="Blitz", match_format=[1, 1]
        )
        cls.threes = Queue.objects.create(
            queue_id=3, game=cls.chess, queue_name="Threes", match_format=[1, 1, 1]
        )
        cls.croquet = Game.objects.create(game_id=3, game_name="Croquet")
        # Explicit ids don't move PostgreSQL's sequences: move them past these
        # ids, or the next game or queue created without one would collide
        with connection.cursor() as cursor:
            for sql in connection.ops.sequence_reset_sql(no_style(), [Game, Queue]):
                cursor.execute(sql)

        cls.alice = make_user("alice")

    def setUp(self):
        self.client = csrf_client(self.alice)

    def assert_queries(self, budget: int):
        return self.assertNumQueries(budget + MIDDLEWARE_QUERIES)

    def tennis_out(self, my_rating=None, my_rating_provisional=None) -> dict:
        return {
            "id": 1,
            "name": "Tennis",
            "icon": "ping_pong",
            "my_rating": my_rating,
            "my_rating_provisional": my_rating_provisional,
            "queues": [
                {"id": 1, "name": "Singles", "icon": "person", "team_sizes": [1, 1]},
                {"id": 2, "name": "Doubles", "icon": "group", "team_sizes": [2, 2]},
            ],
        }


class ListGamesTests(GamesTestCase):
    def test_games(self):
        response = self.client.get("/api/v1/games")
        self.assertEqual(response.status_code, HTTPStatus.OK)
        self.assertEqual(
            response.json(),
            [
                self.tennis_out(),
                {
                    "id": 2,
                    "name": "Chess",
                    "icon": None,
                    "my_rating": None,
                    "my_rating_provisional": None,
                    # Ordered by id
                    "queues": [
                        {"id": 3, "name": "Threes", "icon": None, "team_sizes": [1, 1, 1]},
                        {"id": 4, "name": "Blitz", "icon": None, "team_sizes": [1, 1]},
                    ],
                },
                {
                    "id": 3,
                    "name": "Croquet",
                    "icon": None,
                    "my_rating": None,
                    "my_rating_provisional": None,
                    "queues": [],
                },
            ],
        )

    def test_my_ratings(self):
        # A new player's rating is provisional; an established one isn't
        Rating.objects.create(user=self.alice, game=self.tennis, mu=DEFAULT_MU, sigma=DEFAULT_SIGMA)
        Rating.objects.create(user=self.alice, game=self.chess, mu=30.0, sigma=3.0)
        # Other players' ratings don't matter
        bob = make_user("bob")
        Rating.objects.create(user=bob, game=self.tennis, mu=40.0, sigma=2.0)
        Rating.objects.create(user=bob, game=self.croquet, mu=40.0, sigma=2.0)

        response = self.client.get("/api/v1/games")
        self.assertEqual(response.status_code, HTTPStatus.OK)
        ratings = [
            (game["name"], game["my_rating"], game["my_rating_provisional"])
            for game in response.json()
        ]
        # 1500 + 24 * (30 - 3 * 3) = 2004
        self.assertEqual(
            ratings, [("Tennis", 1500, True), ("Chess", 2004, False), ("Croquet", None, None)]
        )

    def test_icons_are_the_rows_keys(self):
        # Not tied to ids, as the old lookup was
        Game.objects.filter(pk=self.tennis.pk).update(icon="")
        Game.objects.filter(pk=self.chess.pk).update(icon=Icon.PING_PONG)
        Queue.objects.filter(pk=self.singles.pk).update(icon=Icon.GROUP)
        Queue.objects.filter(pk=self.blitz.pk).update(icon=Icon.PERSON)

        response = self.client.get("/api/v1/games")
        self.assertEqual(response.status_code, HTTPStatus.OK)
        icons = [
            (
                game["name"],
                game["icon"],
                [(queue["name"], queue["icon"]) for queue in game["queues"]],
            )
            for game in response.json()
        ]
        self.assertEqual(
            icons,
            [
                ("Tennis", None, [("Singles", "group"), ("Doubles", "group")]),
                ("Chess", "ping_pong", [("Threes", None), ("Blitz", "person")]),
                ("Croquet", None, []),
            ],
        )

    def test_no_games(self):
        Game.objects.all().delete()
        response = self.client.get("/api/v1/games")
        self.assertEqual(response.status_code, HTTPStatus.OK)
        self.assertEqual(response.json(), [])

    def test_query_budget(self):
        for game in (self.tennis, self.chess, self.croquet):
            Rating.objects.create(user=self.alice, game=game, mu=DEFAULT_MU, sigma=DEFAULT_SIGMA)
        for i in range(5):
            Queue.objects.create(game=self.croquet, queue_name=f"Queue {i}", match_format=[1, 1])
            Game.objects.create(game_name=f"Game {i}")

        with self.assert_queries(2):
            response = self.client.get("/api/v1/games")
        self.assertEqual(response.status_code, HTTPStatus.OK)
        self.assertEqual(len(response.json()), 8)

    def test_anonymous(self):
        response = csrf_client().get("/api/v1/games")
        self.assertEqual(response.status_code, HTTPStatus.UNAUTHORIZED)
        self.assertEqual(response.json(), UNAUTHORIZED)


class GetGameTests(GamesTestCase):
    def test_game(self):
        response = self.client.get("/api/v1/games/1")
        self.assertEqual(response.status_code, HTTPStatus.OK)
        self.assertEqual(response.json(), self.tennis_out())

    def test_my_rating(self):
        Rating.objects.create(user=self.alice, game=self.tennis, mu=DEFAULT_MU, sigma=DEFAULT_SIGMA)
        response = self.client.get("/api/v1/games/1")
        self.assertEqual(response.json(), self.tennis_out(1500, True))

        Rating.objects.filter(user=self.alice).update(mu=30.0, sigma=3.0)
        response = self.client.get("/api/v1/games/1")
        self.assertEqual(response.json(), self.tennis_out(2004, False))

    def test_game_without_queues(self):
        response = self.client.get("/api/v1/games/3")
        self.assertEqual(response.status_code, HTTPStatus.OK)
        self.assertEqual(response.json()["queues"], [])

    def test_query_budget(self):
        Rating.objects.create(user=self.alice, game=self.tennis, mu=DEFAULT_MU, sigma=DEFAULT_SIGMA)
        with self.assert_queries(2):
            response = self.client.get("/api/v1/games/1")
        self.assertEqual(response.status_code, HTTPStatus.OK)

    def test_unknown_game(self):
        # Including an id too large for the database's integers
        for game_id in (99, 0, -1, 2**63, 10**30):
            with self.subTest(game_id=game_id):
                response = self.client.get(f"/api/v1/games/{game_id}")
                self.assertEqual(response.status_code, HTTPStatus.NOT_FOUND)
                self.assertEqual(response.json(), NOT_FOUND)

    def test_game_id_not_an_integer(self):
        response = self.client.get("/api/v1/games/tennis")
        self.assertEqual(response.status_code, HTTPStatus.UNPROCESSABLE_CONTENT)
        body = response.json()
        self.assertEqual(body["code"], "validation_error")
        [error] = body["errors"]
        self.assertEqual((error["loc"], error["type"]), (["path", "game_id"], "int_parsing"))

    def test_trailing_slash(self):
        # Not an API URL at all: Django's own 404 page
        response = self.client.get("/api/v1/games/1/")
        self.assertEqual(response.status_code, HTTPStatus.NOT_FOUND)
        self.assertNotEqual(response.get("Content-Type"), "application/json")

    def test_anonymous(self):
        for url in ("/api/v1/games/1", "/api/v1/games/99", "/api/v1/games/tennis"):
            with self.subTest(url=url):
                response = csrf_client().get(url)
                self.assertEqual(response.status_code, HTTPStatus.UNAUTHORIZED)
                self.assertEqual(response.json(), UNAUTHORIZED)


class GamesOpenApiTests(TestCase):
    def setUp(self):
        self.schema = api.get_openapi_schema()

    def test_paths(self):
        paths = self.schema["paths"]
        expected = {
            "/api/v1/games": ("get", {200, 401}),
            "/api/v1/games/{game_id}": ("get", {200, 401, 404, 422}),
        }
        for url, (method, statuses) in expected.items():
            with self.subTest(url=url):
                self.assertEqual(list(paths[url]), [method])
                operation = paths[url][method]
                self.assertEqual(set(operation["responses"]), statuses)
                self.assertEqual(operation["tags"], ["games"])
                self.assertEqual(operation["security"], [{"SessionAuth": []}])

        [parameter] = paths["/api/v1/games/{game_id}"]["get"]["parameters"]
        self.assertEqual(
            (parameter["in"], parameter["name"], parameter["schema"]["type"]),
            ("path", "game_id", "integer"),
        )

    def test_schemas(self):
        schemas = self.schema["components"]["schemas"]
        response = self.schema["paths"]["/api/v1/games"]["get"]["responses"][200]
        self.assertEqual(
            response["content"]["application/json"]["schema"],
            {
                "type": "array",
                "items": {"$ref": "#/components/schemas/GameOut"},
                "title": "Response",
            },
        )
        # Every field is always present, even when it is null
        for name, fields in {
            "GameOut": ["id", "name", "icon", "my_rating", "my_rating_provisional", "queues"],
            "QueueOut": ["id", "name", "icon", "team_sizes"],
        }.items():
            with self.subTest(schema=name):
                self.assertEqual(list(schemas[name]["properties"]), fields)
                self.assertEqual(schemas[name]["required"], fields)
