from datetime import UTC, datetime, timedelta
from http import HTTPStatus
from unittest.mock import patch

from django.test import TestCase

from matchmaking import ratings
from matchmaking.api import api
from matchmaking.api.testing import csrf_client, make_match, make_queue, make_user
from matchmaking.models import Match, Rating, Score
from matchmaking.ratings import DEFAULT_MU, DEFAULT_SIGMA

# Every request loads the session and then the user before the endpoint runs.
# The query budgets (contract §1.10) exclude them.
AUTH_QUERIES = 2

NOT_FOUND = {"code": "not_found", "detail": "Not Found"}
UNAUTHORIZED = {"code": "unauthorized", "detail": "Unauthorized"}

T0 = datetime(2026, 10, 1, 12, 0, tzinfo=UTC)

# Displayed ratings, 1500 + 24 * (mu - 3 * sigma), of the ratings used below
ESTABLISHED_30_3 = 2004  # ordinal 21
ESTABLISHED_25_2 = 1956  # ordinal 19


# A rating with a larger sigma is provisional. The tests pin this threshold, so
# they don't depend on how it is calibrated.
PROVISIONAL_SIGMA = 4.0


def rate(user, game, mu, sigma):
    """Give `user` this rating in `game`."""
    Rating.objects.update_or_create(user=user, game=game, defaults={"mu": mu, "sigma": sigma})


def iso(dt):
    """How the API sends a datetime without microseconds."""
    return dt.astimezone(UTC).isoformat().replace("+00:00", "Z")


def game_json(game):
    return {"id": game.pk, "name": game.game_name}


def queue_json(queue):
    return {"id": queue.pk, "name": queue.queue_name, "game": game_json(queue.game)}


def user_json(user):
    return {"id": user.pk, "username": user.username}


class StatsTestCase(TestCase):
    def setUp(self):
        self.enterContext(patch.object(ratings, "PROVISIONAL_SIGMA", PROVISIONAL_SIGMA))

    def get(self, user, url, params=None):
        client = csrf_client(user) if user is not None else csrf_client()
        return client.get(url, params)

    def get_ok(self, user, url, params=None):
        response = self.get(user, url, params)
        self.assertEqual(response.status_code, HTTPStatus.OK, response.content)
        return response.json()

    def assert_validation_error(self, response, loc, error_type):
        self.assertEqual(response.status_code, HTTPStatus.UNPROCESSABLE_CONTENT)
        body = response.json()
        self.assertEqual(body["code"], "validation_error")
        [error] = body["errors"]
        self.assertEqual((error["loc"], error["type"]), (loc, error_type))


class AccessTests(StatsTestCase):
    @classmethod
    def setUpTestData(cls):
        cls.game = make_queue().game
        cls.urls = [
            "/api/v1/me/stats",
            "/api/v1/me/matches",
            f"/api/v1/me/games/{cls.game.pk}/rating-history",
            f"/api/v1/games/{cls.game.pk}/leaderboard",
        ]

    def test_anonymous(self):
        for url in self.urls:
            with self.subTest(url=url):
                response = self.get(None, url)
                self.assertEqual(response.status_code, HTTPStatus.UNAUTHORIZED)
                self.assertEqual(response.json(), UNAUTHORIZED)

    def test_reads_need_no_csrf_token(self):
        client = csrf_client(make_user("alice"))
        for url in self.urls:
            with self.subTest(url=url):
                response = client.get(url, headers={"X-CSRFToken": ""})
                self.assertEqual(response.status_code, HTTPStatus.OK)

    def test_auth_queries(self):
        # The baseline that the budgets below add to: /me runs no queries of its own
        client = csrf_client(make_user("alice"))
        with self.assertNumQueries(AUTH_QUERIES):
            response = client.get("/api/v1/me")
        self.assertEqual(response.status_code, HTTPStatus.OK)

    def test_non_integer_game_id(self):
        user = make_user("alice")
        for url in ["/api/v1/me/games/x/rating-history", "/api/v1/games/x/leaderboard"]:
            with self.subTest(url=url):
                response = self.get(user, url)
                self.assert_validation_error(response, ["path", "game_id"], "int_parsing")

    def test_unknown_game(self):
        user = make_user("alice")
        for game_id in [self.game.pk + 1, 10**20, -(10**20)]:
            for url in [
                f"/api/v1/me/games/{game_id}/rating-history",
                f"/api/v1/games/{game_id}/leaderboard",
            ]:
                with self.subTest(url=url):
                    response = self.get(user, url)
                    self.assertEqual(response.status_code, HTTPStatus.NOT_FOUND)
                    self.assertEqual(response.json(), NOT_FOUND)


class OpenApiTests(TestCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.schema = api.get_openapi_schema()

    def test_paths(self):
        expected = {
            "/api/v1/me/stats": {200, 401},
            "/api/v1/me/matches": {200, 401, 422},
            "/api/v1/me/games/{game_id}/rating-history": {200, 401, 404, 422},
            "/api/v1/games/{game_id}/leaderboard": {200, 401, 404, 422},
        }
        for path, statuses in expected.items():
            with self.subTest(path=path):
                operations = self.schema["paths"][path]
                self.assertEqual(set(operations), {"get"})
                operation = operations["get"]
                self.assertEqual(operation["tags"], ["stats"])
                self.assertEqual(operation["security"], [{"SessionAuth": []}])
                self.assertEqual(set(operation["responses"]), statuses)
                for status in statuses - {200}:
                    self.assertEqual(
                        operation["responses"][status]["content"]["application/json"]["schema"],
                        {"$ref": "#/components/schemas/ErrorOut"},
                    )

    def test_responses(self):
        expected = {
            "/api/v1/me/stats": "UserStatsOut",
            "/api/v1/me/matches": "MatchHistoryPageOut",
            "/api/v1/me/games/{game_id}/rating-history": "RatingHistoryOut",
            "/api/v1/games/{game_id}/leaderboard": "LeaderboardPageOut",
        }
        for path, schema_name in expected.items():
            with self.subTest(path=path):
                response = self.schema["paths"][path]["get"]["responses"][200]
                self.assertEqual(
                    response["content"]["application/json"]["schema"],
                    {"$ref": f"#/components/schemas/{schema_name}"},
                )

    def test_query_parameters(self):
        expected = {
            "/api/v1/me/matches": {"page", "page_size", "game_id"},
            "/api/v1/me/games/{game_id}/rating-history": {"game_id", "limit"},
            "/api/v1/games/{game_id}/leaderboard": {"game_id", "page", "page_size"},
        }
        for path, names in expected.items():
            with self.subTest(path=path):
                parameters = self.schema["paths"][path]["get"]["parameters"]
                self.assertEqual({parameter["name"] for parameter in parameters}, names)

    def test_every_field_is_present(self):
        # Nullable fields have no default, so clients always get them (contract §1.4)
        schemas = self.schema["components"]["schemas"]
        for name in [
            "UserGameStatsOut",
            "UserStatsOut",
            "MatchSummaryOut",
            "MatchHistoryPageOut",
            "RatingPointOut",
            "RatingHistoryOut",
            "LeaderboardEntryOut",
            "LeaderboardPageOut",
        ]:
            with self.subTest(schema=name):
                schema = schemas[name]
                self.assertEqual(set(schema["required"]), set(schema["properties"]))


class MyStatsTests(StatsTestCase):
    url = "/api/v1/me/stats"

    @classmethod
    def setUpTestData(cls):
        cls.alice, cls.bob, cls.carol, cls.dave = (
            make_user(name) for name in ["alice", "bob", "carol", "dave"]
        )
        cls.tennis = make_queue("Tennis", "Singles")
        cls.chess = make_queue("Chess", "Blitz")

    def stats(self, user):
        return self.get_ok(user, self.url)

    def test_without_ratings(self):
        self.assertEqual(
            self.stats(self.alice),
            {
                "matches_played": 0,
                "games": [],
                "highest_rated_game": None,
                "most_played_game": None,
            },
        )

    def test_stats(self):
        tennis, chess = self.tennis.game, self.chess.game
        # In tennis, Alice is the most played but not the highest rated game
        for _ in range(3):
            make_match(self.tennis, [[self.alice], [self.bob]], concluded=True)
        make_match(self.tennis, [[self.alice], [self.dave]], scores=[1, 0])  # not concluded
        make_match(self.chess, [[self.carol], [self.alice]], concluded=True)
        make_match(self.chess, [[self.carol], [self.bob]], concluded=True)  # not Alice's

        rate(self.alice, tennis, 30.0, 3.0)  # ordinal 21
        rate(self.bob, tennis, 32.0, 3.0)  # ordinal 23
        rate(self.carol, tennis, 60.0, 5.0)  # ordinal 45, provisional, so not ranked
        rate(self.dave, tennis, 20.0, 3.0)  # ordinal 11
        rate(self.alice, chess, 35.0, 3.0)  # ordinal 26
        # Carol and Bob stay provisional in chess

        tennis_stats = {
            "game": game_json(tennis),
            "rating": 2004,
            "provisional": False,
            "rank": 2,
            "players_ranked": 3,
            "matches_played": 3,
        }
        chess_stats = {
            "game": game_json(chess),
            "rating": 2124,
            "provisional": False,
            "rank": 1,
            "players_ranked": 1,
            "matches_played": 1,
        }
        self.assertEqual(
            self.stats(self.alice),
            {
                "matches_played": 4,
                "games": [tennis_stats, chess_stats],
                "highest_rated_game": chess_stats,
                "most_played_game": tennis_stats,
            },
        )

    def test_provisional_rating(self):
        make_match(self.tennis, [[self.alice], [self.bob]])
        rate(self.bob, self.tennis.game, 30.0, 3.0)

        stats = self.stats(self.alice)
        self.assertEqual(
            stats["games"],
            [
                {
                    "game": game_json(self.tennis.game),
                    "rating": 1500,
                    "provisional": True,
                    "rank": None,
                    "players_ranked": 1,
                    "matches_played": 0,
                }
            ],
        )
        self.assertEqual(stats["highest_rated_game"], stats["games"][0])
        self.assertEqual(stats["matches_played"], 0)
        self.assertIsNone(stats["most_played_game"])

    def test_tied_ratings_share_a_rank(self):
        game = self.tennis.game
        rate(self.alice, game, 30.0, 3.0)  # ordinal 21
        rate(self.bob, game, 30.0, 3.0)  # ordinal 21
        rate(self.carol, game, 25.0, 2.0)  # ordinal 19
        rate(self.dave, game, 40.0, 3.0)  # ordinal 31

        ranks = {
            user.username: self.stats(user)["games"][0]["rank"]
            for user in [self.alice, self.bob, self.carol, self.dave]
        }
        self.assertEqual(ranks, {"dave": 1, "alice": 2, "bob": 2, "carol": 4})

    def test_highest_rated_game_ties(self):
        # Equal ratings: the game with the lower id
        rate(self.alice, self.tennis.game, 30.0, 3.0)
        rate(self.alice, self.chess.game, 30.0, 3.0)
        stats = self.stats(self.alice)
        self.assertEqual(stats["highest_rated_game"]["game"], game_json(self.tennis.game))

        # Ranked by the ordinal, not the mu
        rate(self.alice, self.tennis.game, 40.0, 7.0)  # ordinal 19
        stats = self.stats(self.alice)
        self.assertEqual(stats["highest_rated_game"]["game"], game_json(self.chess.game))

    def test_most_played_game_ties(self):
        make_match(self.tennis, [[self.alice], [self.bob]], concluded=True)
        make_match(self.chess, [[self.alice], [self.bob]], concluded=True)
        rate(self.alice, self.tennis.game, 30.0, 3.0)
        rate(self.alice, self.chess.game, 30.0, 3.0)

        # Equal matches and ratings: the game with the lower id
        stats = self.stats(self.alice)
        self.assertEqual(stats["most_played_game"]["game"], game_json(self.tennis.game))

        # Equal matches: the higher rated game
        rate(self.alice, self.chess.game, 31.0, 3.0)
        stats = self.stats(self.alice)
        self.assertEqual(stats["most_played_game"]["game"], game_json(self.chess.game))

    def test_query_budget(self):
        for i in range(3):
            queue = make_queue(f"Game {i}")
            for _ in range(2):
                make_match(queue, [[self.alice], [self.bob]], concluded=True)
            rate(self.alice, queue.game, 30.0 + i, 3.0)
            rate(self.bob, queue.game, 30.0 - i, 3.0)

        client = csrf_client(self.alice)
        with self.assertNumQueries(AUTH_QUERIES + 2):
            response = client.get(self.url)
        self.assertEqual(response.status_code, HTTPStatus.OK)
        self.assertEqual(len(response.json()["games"]), 3)
        self.assertEqual(response.json()["matches_played"], 6)

        # The same without any ratings
        client = csrf_client(make_user("newcomer"))
        with self.assertNumQueries(AUTH_QUERIES + 2):
            response = client.get(self.url)
        self.assertEqual(response.json()["games"], [])


class MatchHistoryTests(StatsTestCase):
    url = "/api/v1/me/matches"

    @classmethod
    def setUpTestData(cls):
        cls.alice, cls.bob, cls.carol = (make_user(name) for name in ["alice", "bob", "carol"])
        cls.tennis = make_queue("Tennis", "Singles")
        cls.chess = make_queue("Chess", "Blitz")

    def history(self, user=None, **params):
        return self.get_ok(user or self.alice, self.url, params)

    def ids(self, page):
        return [item["id"] for item in page["items"]]

    def test_without_matches(self):
        self.assertEqual(
            self.history(),
            {"items": [], "count": 0, "page": 1, "page_size": 20, "num_pages": 1},
        )

    def test_items(self):
        concluded = make_match(
            self.tennis,
            [[self.alice], [self.bob]],
            scores=[11, 7],
            confirmed={self.alice, self.bob},
            concluded=True,
            # From (25, 25/3), shown as 1500, to (27, 7), shown as 1644
            rating_changes={self.alice: (27.0, 7.0), self.bob: (23.0, 7.0)},
            created_at=T0.replace(microsecond=123456),
            concluded_at=T0 + timedelta(hours=5),
        )
        awaiting_confirmation = make_match(
            self.chess,
            [[self.carol], [self.alice]],
            scores=[3, 5],
            confirmed={self.alice},
            created_at=T0 + timedelta(hours=2),
        )
        awaiting_scores = make_match(
            self.tennis, [[self.bob], [self.alice]], created_at=T0 + timedelta(hours=3)
        )
        make_match(self.tennis, [[self.bob], [self.carol]])  # not Alice's

        self.assertEqual(
            self.history()["items"],
            [
                {
                    "id": concluded.pk,
                    "queue": queue_json(self.tennis),
                    "created_at": "2026-10-01T12:00:00.123Z",
                    "concluded_at": "2026-10-01T17:00:00Z",
                    "status": "concluded",
                    "my_team_index": 0,
                    "needs_my_confirmation": False,
                    "rating_after": 1644,
                    "provisional": True,
                    "rating_delta": 144,
                },
                {
                    "id": awaiting_scores.pk,
                    "queue": queue_json(self.tennis),
                    "created_at": "2026-10-01T15:00:00Z",
                    "concluded_at": None,
                    "status": "awaiting_scores",
                    "my_team_index": 1,
                    "needs_my_confirmation": False,
                    "rating_after": None,
                    "provisional": None,
                    "rating_delta": None,
                },
                {
                    "id": awaiting_confirmation.pk,
                    "queue": queue_json(self.chess),
                    "created_at": "2026-10-01T14:00:00Z",
                    "concluded_at": None,
                    "status": "awaiting_confirmation",
                    "my_team_index": 1,
                    "needs_my_confirmation": False,  # Alice has confirmed
                    "rating_after": None,
                    "provisional": None,
                    "rating_delta": None,
                },
            ],
        )
        # Bob lost: his mu went down, but his displayed rating went up as it
        # became more certain
        [bobs_item] = [
            item for item in self.history(self.bob)["items"] if item["status"] == "concluded"
        ]
        self.assertEqual(
            (bobs_item["rating_after"], bobs_item["provisional"], bobs_item["rating_delta"]),
            (1548, True, 48),
        )

    def test_needs_my_confirmation(self):
        # Alice reported the result, which counts as her confirmation
        match = make_match(
            self.tennis,
            [[self.alice, self.carol], [self.bob]],
            scores=[11, 7],
            confirmed={self.alice},
        )

        def needs_confirmation(user):
            [item] = self.history(user)["items"]
            return item["needs_my_confirmation"]

        self.assertEqual(
            {
                user.username: needs_confirmation(user)
                for user in [self.alice, self.bob, self.carol]
            },
            {"alice": False, "bob": True, "carol": True},
        )

        # Not before every score is reported
        Score.objects.filter(match=match, team=1).update(score=None)
        self.assertFalse(needs_confirmation(self.bob))

        # Nor after the match has concluded
        Score.objects.filter(match=match, team=1).update(score=7)
        Match.objects.filter(pk=match.pk).update(has_concluded=True)
        self.assertFalse(needs_confirmation(self.bob))

    def test_established_rating(self):
        make_match(
            self.tennis,
            [[self.alice], [self.bob]],
            scores=[11, 7],
            concluded=True,
            # From (25, 25/3), shown as 1500, to (30, 4), shown as 1932. A sigma
            # of exactly the threshold is established.
            rating_changes={self.alice: (30.0, PROVISIONAL_SIGMA)},
        )
        [item] = self.history()["items"]
        self.assertEqual(
            (item["rating_after"], item["provisional"], item["rating_delta"]), (1932, False, 432)
        )

    def test_partial_report_awaits_scores(self):
        # The old per-team endpoint can leave one team's score set
        match = make_match(self.tennis, [[self.alice], [self.bob]])
        Score.objects.filter(match=match, user=self.alice).update(score=11)
        [item] = self.history()["items"]
        self.assertEqual(item["status"], "awaiting_scores")

    def test_rating_changes_without_sigmas(self):
        # Matches rated before sigmas were stored have no displayed rating changes
        match = make_match(
            self.tennis,
            [[self.alice], [self.bob]],
            scores=[11, 7],
            concluded=True,
            rating_changes={self.alice: (27.0, 7.0)},
        )
        Score.objects.filter(match=match).update(sigma_before=None, sigma_after=None)
        [item] = self.history()["items"]
        self.assertEqual(item["status"], "concluded")
        self.assertEqual(
            (item["rating_after"], item["provisional"], item["rating_delta"]), (None, None, None)
        )

    def test_order(self):
        # Newest first by when the match concluded, or else was created
        def match(created, concluded=None):
            return make_match(
                self.tennis,
                [[self.alice], [self.bob]],
                concluded=concluded is not None,
                created_at=T0 + timedelta(hours=created),
                concluded_at=T0 + timedelta(hours=concluded) if concluded is not None else None,
            )

        concluded_late = match(created=0, concluded=10)
        in_progress = match(created=5)
        concluded_early = match(created=1, concluded=2)
        same_time = match(created=5)  # tied with in_progress: the higher id first
        legacy = match(created=3, concluded=0)
        Match.objects.filter(pk=legacy.pk).update(concluded_at=None)  # concluded before #4

        self.assertEqual(
            self.ids(self.history()),
            [concluded_late.pk, same_time.pk, in_progress.pk, legacy.pk, concluded_early.pk],
        )

    def test_pages(self):
        matches = [
            make_match(
                self.tennis, [[self.alice], [self.bob]], created_at=T0 + timedelta(minutes=i)
            )
            for i in range(5)
        ]
        newest_first = [match.pk for match in reversed(matches)]

        page = self.history(page_size=2)
        self.assertEqual(
            {key: value for key, value in page.items() if key != "items"},
            {"count": 5, "page": 1, "page_size": 2, "num_pages": 3},
        )
        self.assertEqual(self.ids(page), newest_first[:2])
        self.assertEqual(self.ids(self.history(page=2, page_size=2)), newest_first[2:4])
        self.assertEqual(self.ids(self.history(page=3, page_size=2)), newest_first[4:])

        for past_the_end in [4, 10**20]:
            with self.subTest(page=past_the_end):
                self.assertEqual(
                    self.history(page=past_the_end, page_size=2),
                    {"items": [], "count": 5, "page": past_the_end, "page_size": 2, "num_pages": 3},
                )

        self.assertEqual(self.ids(self.history(page_size=100)), newest_first)

    def test_invalid_query(self):
        for params, loc, error_type in [
            ({"page": 0}, ["query", "page"], "greater_than_equal"),
            ({"page_size": 0}, ["query", "page_size"], "greater_than_equal"),
            ({"page_size": 101}, ["query", "page_size"], "less_than_equal"),
            ({"page": "x"}, ["query", "page"], "int_parsing"),
            ({"game_id": "x"}, ["query", "game_id"], "int_parsing"),
        ]:
            with self.subTest(params=params):
                response = self.get(self.alice, self.url, params)
                self.assert_validation_error(response, loc, error_type)

    def test_game_filter(self):
        tennis_match = make_match(self.tennis, [[self.alice], [self.bob]])
        chess_match = make_match(self.chess, [[self.alice], [self.bob]])
        other_tennis_queue = make_queue("Tennis", "Doubles", [2, 2])
        doubles_match = make_match(other_tennis_queue, [[self.alice, self.carol], [self.bob]])

        page = self.history(game_id=self.tennis.game.pk)
        self.assertEqual(sorted(self.ids(page)), [tennis_match.pk, doubles_match.pk])
        self.assertEqual(page["count"], 2)
        self.assertEqual(self.ids(self.history(game_id=self.chess.game.pk)), [chess_match.pk])

        # An unknown game has no matches
        for game_id in [self.chess.game.pk + 1, 10**20, -(10**20)]:
            with self.subTest(game_id=game_id):
                self.assertEqual(
                    self.history(game_id=game_id),
                    {"items": [], "count": 0, "page": 1, "page_size": 20, "num_pages": 1},
                )

    def test_query_budget(self):
        for i in range(4):
            queue = make_queue(f"Game {i}")
            make_match(queue, [[self.alice], [self.bob]])
            make_match(
                queue,
                [[self.bob], [self.alice]],
                scores=[1, 2],
                concluded=True,
                rating_changes={self.alice: (26.0, 7.0)},
            )

        client = csrf_client(self.alice)
        with self.assertNumQueries(AUTH_QUERIES + 2):
            response = client.get(self.url)
        self.assertEqual(response.json()["count"], 8)

        # Filtering by game adds none: it doesn't look the game up
        with self.assertNumQueries(AUTH_QUERIES + 2):
            response = client.get(self.url, {"game_id": queue.game.pk})
        self.assertEqual(response.json()["count"], 2)

        # A page past the end only counts
        with self.assertNumQueries(AUTH_QUERIES + 1):
            response = client.get(self.url, {"page": 2})
        self.assertEqual(response.json()["items"], [])


class RatingHistoryTests(StatsTestCase):
    @classmethod
    def setUpTestData(cls):
        cls.alice, cls.bob = make_user("alice"), make_user("bob")
        cls.tennis = make_queue("Tennis", "Singles")
        cls.chess = make_queue("Chess", "Blitz")
        cls.url = f"/api/v1/me/games/{cls.tennis.game.pk}/rating-history"

    def history(self, user=None, **params):
        return self.get_ok(user or self.alice, self.url, params)

    def play(self, alice_after, *, created, concluded, queue=None):
        """A match Alice won, which changed her rating to `alice_after` (mu, sigma)."""
        return make_match(
            queue or self.tennis,
            [[self.alice], [self.bob]],
            scores=[1, 0],
            confirmed={self.alice, self.bob},
            concluded=True,
            rating_changes={self.alice: alice_after},
            created_at=T0 + timedelta(hours=created),
            concluded_at=T0 + timedelta(hours=concluded),
        )

    def test_without_matches(self):
        self.assertEqual(self.history(), {"points": []})

    def test_points(self):
        # Concluded before #4 stored the time; ordered by its creation time
        legacy = self.play((26.0, 8.0), created=-1, concluded=0)  # 1500 -> 1548
        Match.objects.filter(pk=legacy.pk).update(concluded_at=None)
        first = self.play((27.0, 7.0), created=0, concluded=1)  # -> 1644
        second = self.play((29.0, 6.0), created=2, concluded=3)  # -> 1764
        # Created before the second match, concluded after it, and no longer
        # provisional
        third = self.play((30.0, PROVISIONAL_SIGMA), created=0.5, concluded=6)  # -> 1932

        # Left out: unconcluded matches, other games, other players' matches, and
        # matches rated before sigmas were stored
        make_match(self.tennis, [[self.alice], [self.bob]], scores=[1, 0])
        self.play((40.0, 3.0), created=7, concluded=8, queue=self.chess)
        make_match(self.tennis, [[self.bob], [make_user("carol")]], concluded=True)
        no_sigmas = self.play((31.0, 5.0), created=9, concluded=10)
        Score.objects.filter(match=no_sigmas).update(sigma_before=None, sigma_after=None)

        self.assertEqual(
            self.history()["points"],
            [
                {
                    "match_id": legacy.pk,
                    "created_at": iso(T0 - timedelta(hours=1)),
                    "concluded_at": None,
                    "rating": 1548,
                    "provisional": True,
                    "rating_delta": 48,
                },
                {
                    "match_id": first.pk,
                    "created_at": "2026-10-01T12:00:00Z",
                    "concluded_at": "2026-10-01T13:00:00Z",
                    "rating": 1644,
                    "provisional": True,
                    "rating_delta": 96,
                },
                {
                    "match_id": second.pk,
                    "created_at": "2026-10-01T14:00:00Z",
                    "concluded_at": "2026-10-01T15:00:00Z",
                    "rating": 1764,
                    "provisional": True,
                    "rating_delta": 120,
                },
                {
                    "match_id": third.pk,
                    "created_at": "2026-10-01T12:30:00Z",
                    "concluded_at": "2026-10-01T18:00:00Z",
                    "rating": 1932,
                    "provisional": False,
                    "rating_delta": 168,
                },
            ],
        )

    def test_limit(self):
        matches = [self.play((25.0 + i / 10, 5.0), created=i, concluded=i + 0.5) for i in range(51)]
        newest = [match.pk for match in matches]

        points = self.history()["points"]
        self.assertEqual([point["match_id"] for point in points], newest[-50:])

        points = self.history(limit=3)["points"]
        self.assertEqual([point["match_id"] for point in points], newest[-3:])
        # Each delta leads from the previous point when matches conclude in order
        for previous, point in zip(points, points[1:], strict=False):
            self.assertEqual(point["rating"] - point["rating_delta"], previous["rating"])

        points = self.history(limit=500)["points"]
        self.assertEqual(len(points), 51)

    def test_invalid_limit(self):
        for limit, error_type in [
            (0, "greater_than_equal"),
            (501, "less_than_equal"),
            ("x", "int_parsing"),
        ]:
            with self.subTest(limit=limit):
                response = self.get(self.alice, self.url, {"limit": limit})
                self.assert_validation_error(response, ["query", "limit"], error_type)

    def test_query_budget(self):
        for i in range(5):
            self.play((26.0 + i, 7.0), created=i, concluded=i)

        # The game and the points
        client = csrf_client(self.alice)
        with self.assertNumQueries(AUTH_QUERIES + 2):
            response = client.get(self.url)
        self.assertEqual(len(response.json()["points"]), 5)

        client = csrf_client(self.bob)
        with self.assertNumQueries(AUTH_QUERIES + 2):
            response = client.get(self.url)
        self.assertEqual(response.json()["points"], [])


class LeaderboardTests(StatsTestCase):
    @classmethod
    def setUpTestData(cls):
        cls.queue = make_queue("Tennis", "Singles")
        game = cls.queue.game
        cls.url = f"/api/v1/games/{game.pk}/leaderboard"
        cls.users = {
            name: make_user(name) for name in ["alice", "bob", "carol", "dave", "erin", "frank"]
        }
        cls.grace = make_user("grace")  # no rating
        rate(cls.users["bob"], game, 30.0, 3.0)  # ordinal 21
        rate(cls.users["alice"], game, 30.0, 3.0)  # ordinal 21
        rate(cls.users["carol"], game, 25.0, 2.0)  # ordinal 19
        rate(cls.users["dave"], game, 60.0, 5.0)  # ordinal 45, provisional
        rate(cls.users["erin"], game, DEFAULT_MU, DEFAULT_SIGMA)  # ordinal 0, provisional
        rate(cls.users["frank"], game, 20.0, 6.0)  # ordinal 2, provisional
        rate(cls.users["alice"], make_queue("Chess").game, 50.0, 1.0)  # another game

    def entry(self, name, rank, rating, provisional):
        return {
            "rank": rank,
            "user": user_json(self.users[name]),
            "rating": rating,
            "provisional": provisional,
        }

    @property
    def everyone(self):
        # Established players by rating, then provisional ones by rating
        return [
            self.entry("alice", 1, ESTABLISHED_30_3, False),
            self.entry("bob", 1, ESTABLISHED_30_3, False),  # tied: by username
            self.entry("carol", 3, ESTABLISHED_25_2, False),
            self.entry("dave", None, 2580, True),
            self.entry("frank", None, 1548, True),
            self.entry("erin", None, 1500, True),
        ]

    def leaderboard(self, user=None, **params):
        return self.get_ok(user or self.users["alice"], self.url, params)

    def test_leaderboard(self):
        self.assertEqual(
            self.leaderboard(),
            {
                "items": self.everyone,
                "count": 6,
                "page": 1,
                "page_size": 50,
                "num_pages": 1,
                "me": self.everyone[0],
            },
        )

    def test_pages(self):
        everyone = self.everyone
        for page, items in enumerate([everyone[0:2], everyone[2:4], everyone[4:6], []], start=1):
            with self.subTest(page=page):
                result = self.leaderboard(page=page, page_size=2)
                self.assertEqual(result["items"], items)
                self.assertEqual((result["count"], result["num_pages"]), (6, 3))

        # Ties share a rank across pages
        self.assertEqual(self.leaderboard(page=2, page_size=1)["items"], [everyone[1]])

        result = self.leaderboard(page=10**20)
        self.assertEqual((result["items"], result["count"]), ([], 6))

    def test_me(self):
        everyone = {entry["user"]["username"]: entry for entry in self.everyone}
        for name in ["bob", "carol", "frank"]:
            with self.subTest(name=name):
                # On another page than the first
                result = self.leaderboard(self.users[name], page_size=1)
                self.assertEqual(result["me"], everyone[name])
                self.assertNotIn(everyone[name], result["items"])

        self.assertIsNone(self.leaderboard(self.grace)["me"])

    def test_invalid_query(self):
        for params, loc, error_type in [
            ({"page": 0}, ["query", "page"], "greater_than_equal"),
            ({"page_size": 0}, ["query", "page_size"], "greater_than_equal"),
            ({"page_size": 101}, ["query", "page_size"], "less_than_equal"),
        ]:
            with self.subTest(params=params):
                response = self.get(self.grace, self.url, params)
                self.assert_validation_error(response, loc, error_type)

    def test_empty_game(self):
        game = make_queue("Squash").game
        result = self.get_ok(self.grace, f"/api/v1/games/{game.pk}/leaderboard")
        self.assertEqual(
            result,
            {"items": [], "count": 0, "page": 1, "page_size": 50, "num_pages": 1, "me": None},
        )

    def test_ranks_match_my_stats(self):
        leaderboard = self.leaderboard()["items"]
        players_ranked = sum(1 for entry in leaderboard if not entry["provisional"])
        for entry in leaderboard:
            name = entry["user"]["username"]
            with self.subTest(name=name):
                [stats] = [
                    game
                    for game in self.get_ok(self.users[name], "/api/v1/me/stats")["games"]
                    if game["game"]["id"] == self.queue.game.pk
                ]
                self.assertEqual(
                    (stats["rank"], stats["rating"], stats["provisional"]),
                    (entry["rank"], entry["rating"], entry["provisional"]),
                )
                self.assertEqual(stats["players_ranked"], players_ranked)

    def test_query_budget(self):
        for i in range(10):
            rate(make_user(f"player{i}"), self.queue.game, 20.0 + i, 2.0 + i / 2)

        # The game, the count, the page, and my entry with its rank
        for user, me in [
            (self.users["carol"], self.entry("carol", 3, ESTABLISHED_25_2, False)),
            (self.users["frank"], self.entry("frank", None, 1548, True)),
            (self.grace, None),
        ]:
            client = csrf_client(user)
            with self.subTest(user=user.username), self.assertNumQueries(AUTH_QUERIES + 4):
                response = client.get(self.url, {"page_size": 5})
            self.assertEqual(response.json()["me"], me)
            self.assertEqual(len(response.json()["items"]), 5)

        # A page past the end skips the page, but not my entry
        client = csrf_client(self.users["carol"])
        with self.assertNumQueries(AUTH_QUERIES + 3):
            response = client.get(self.url, {"page": 100})
        self.assertEqual(response.json()["items"], [])
        self.assertEqual(response.json()["me"], self.entry("carol", 3, ESTABLISHED_25_2, False))
