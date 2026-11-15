"""Migrations that convert data, run forwards and backwards."""

from django.db import connection
from django.db.migrations.executor import MigrationExecutor
from django.test import TransactionTestCase
from django.utils import timezone

APP = "matchmaking"


class MigrationTestCase(TransactionTestCase):
    """Moves the test database between migrations, and back to the latest after each test."""

    def migrate(self, name: str):
        """Migrate this app to the migration `name`; returns the models at that state."""
        MigrationExecutor(connection).migrate([(APP, name)])
        return MigrationExecutor(connection).loader.project_state([(APP, name)]).apps

    def tearDown(self):
        executor = MigrationExecutor(connection)
        executor.migrate(executor.loader.graph.leaf_nodes())
        super().tearDown()


class MatchFormatMigrationTests(MigrationTestCase):
    before = "0013_remove_placeholder_columns"
    after = "0016_match_format_as_json"

    def test_forwards_and_backwards(self):
        apps = self.migrate(self.before)
        game = apps.get_model(APP, "Game").objects.create(game_name="Tennis")
        queues = apps.get_model(APP, "Queue").objects
        for name, match_format in [
            ("Singles", "1,1"),
            ("Doubles", "2,2"),
            ("1v2", " 1, 2 "),
            ("Threes", "1,1,1"),
        ]:
            queues.create(game=game, queue_name=name, match_format=match_format)
        handicaps = apps.get_model(APP, "FormatHandicap").objects
        handicaps.create(game=game, team_sizes="1,2", team_size=1, mu=3.0, sigma=4.0)
        handicaps.create(game=game, team_sizes="1,2,3", team_size=2, mu=5.0, sigma=6.0)

        apps = self.migrate(self.after)
        queues = apps.get_model(APP, "Queue").objects
        self.assertEqual(
            dict(queues.values_list("queue_name", "match_format")),
            {"Singles": [1, 1], "Doubles": [2, 2], "1v2": [1, 2], "Threes": [1, 1, 1]},
        )
        handicaps = apps.get_model(APP, "FormatHandicap").objects
        self.assertEqual(
            sorted(handicaps.values_list("team_sizes", "team_size", "mu", "sigma")),
            [([1, 2], 1, 3.0, 4.0), ([1, 2, 3], 2, 5.0, 6.0)],
        )
        # The matchmaker looks handicaps up by their team sizes
        self.assertEqual(handicaps.get(team_sizes=[1, 2]).mu, 3.0)

        apps = self.migrate(self.before)
        queues = apps.get_model(APP, "Queue").objects
        self.assertEqual(
            dict(queues.values_list("queue_name", "match_format")),
            {"Singles": "1,1", "Doubles": "2,2", "1v2": "1,2", "Threes": "1,1,1"},
        )
        handicaps = apps.get_model(APP, "FormatHandicap").objects
        self.assertEqual(
            sorted(handicaps.values_list("team_sizes", "team_size")), [("1,2", 1), ("1,2,3", 2)]
        )

    def test_unreadable_format_stops_the_migration(self):
        apps = self.migrate(self.before)
        game = apps.get_model(APP, "Game").objects.create(game_name="Tennis")
        queue = apps.get_model(APP, "Queue").objects.create(
            game=game, queue_name="Doubles", match_format="2v2"
        )

        with self.assertRaisesMessage(
            ValueError, f"Queue {queue.pk} (Doubles) has the match format '2v2'"
        ):
            self.migrate(self.after)

        # It stopped before converting anything, so it migrates once the
        # format is corrected
        queues = self.migrate("0014_match_format_as_text").get_model(APP, "Queue").objects
        self.assertEqual(queues.get().match_format, "2v2")
        queues.update(match_format="2,2")
        queues = self.migrate(self.after).get_model(APP, "Queue").objects
        self.assertEqual(queues.get().match_format, [2, 2])


class IconMigrationTests(MigrationTestCase):
    before = "0017_game_icon_queue_icon"
    after = "0018_icons_from_ids"

    def test_keeps_the_old_icons(self):
        apps = self.migrate(self.before)
        games = apps.get_model(APP, "Game").objects
        tennis = games.create(game_id=1, game_name="Tennis")
        chess = games.create(game_id=2, game_name="Chess")
        queues = apps.get_model(APP, "Queue").objects
        for queue_id, game, name in [
            (1, tennis, "Singles"),
            (2, tennis, "Doubles"),
            (3, tennis, "Triples"),
            (4, chess, "Blitz"),
        ]:
            queues.create(queue_id=queue_id, game=game, queue_name=name, match_format=[1, 1])

        apps = self.migrate(self.after)
        games = apps.get_model(APP, "Game").objects
        self.assertEqual(
            dict(games.values_list("game_name", "icon")), {"Tennis": "ping_pong", "Chess": ""}
        )
        queues = apps.get_model(APP, "Queue").objects
        self.assertEqual(
            dict(queues.values_list("queue_name", "icon")),
            {"Singles": "person", "Doubles": "group", "Triples": "", "Blitz": ""},
        )

        # Backwards, the icons stay until their columns go
        games = self.migrate(self.before).get_model(APP, "Game").objects
        self.assertEqual(games.get(game_id=1).icon, "ping_pong")

    def test_only_rows_the_old_lookup_knew(self):
        apps = self.migrate(self.before)
        games = apps.get_model(APP, "Game").objects
        # Already given an icon in the admin: kept
        tennis = games.create(game_id=1, game_name="Tennis", icon="group")
        chess = games.create(game_id=2, game_name="Chess")
        queues = apps.get_model(APP, "Queue").objects
        # The old lookup only knew queues 1 and 2 of game 1
        queues.create(queue_id=1, game=chess, queue_name="Blitz", match_format=[1, 1])
        queues.create(queue_id=2, game=tennis, queue_name="Doubles", match_format=[2, 2])

        apps = self.migrate(self.after)
        games = apps.get_model(APP, "Game").objects
        self.assertEqual(
            dict(games.values_list("game_name", "icon")), {"Tennis": "group", "Chess": ""}
        )
        queues = apps.get_model(APP, "Queue").objects
        self.assertEqual(
            dict(queues.values_list("queue_name", "icon")), {"Blitz": "", "Doubles": "group"}
        )


class TeamNameMigrationTests(MigrationTestCase):
    before = "0018_icons_from_ids"
    after = "0019_score_team_name_not_null"

    def test_null_names_become_blank(self):
        apps = self.migrate(self.before)
        users = apps.get_model("auth", "User").objects
        alice = users.create(username="alice")
        bob = users.create(username="bob")
        game = apps.get_model(APP, "Game").objects.create(game_name="Tennis")
        queue = apps.get_model(APP, "Queue").objects.create(
            game=game, queue_name="Singles", match_format=[1, 1]
        )
        match = apps.get_model(APP, "Match").objects.create(queue=queue, timestamp=timezone.now())
        scores = apps.get_model(APP, "Score").objects
        scores.create(match=match, user=alice, team=0, team_name=None)
        scores.create(match=match, user=bob, team=1, team_name="Aces")

        # Django fills the NULLs from the field's new default
        apps = self.migrate(self.after)
        scores = apps.get_model(APP, "Score").objects
        self.assertEqual(
            dict(scores.values_list("user__username", "team_name")), {"alice": "", "bob": "Aces"}
        )

        # Backwards, the names stay as they are
        scores = self.migrate(self.before).get_model(APP, "Score").objects
        self.assertEqual(
            dict(scores.values_list("user__username", "team_name")), {"alice": "", "bob": "Aces"}
        )
