"""
Every change to what `GET /matchmaking/status` or `GET /matches/{id}` answers
publishes to the right users, after its transaction commits, and never fails
the change itself.
"""

import asyncio
from datetime import timedelta
from unittest import mock

from channels.layers import InMemoryChannelLayer
from django.conf import settings
from django.db import transaction
from django.test import TestCase, override_settings
from django.utils import timezone

from matchmaking import live, matchmaker, scoring
from matchmaking.api.testing import csrf_client, make_match, make_queue, make_user
from matchmaking.live import publish
from matchmaking.live.publish import session_hash
from matchmaking.live.testing import listen, live_updates_on, received
from matchmaking.models import Ticket

MATCHMAKING_CHANGED = {"type": "live.event", "event": {"type": "matchmaking.changed"}}

TICKET_URL = "/api/v1/matchmaking/ticket"


def match_changed(match_id: int) -> dict:
    return {"type": "live.event", "event": {"type": "match.changed", "match_id": match_id}}


def result(*scores: int) -> dict:
    """A `ScoresIn` body with each team's score, in team order."""
    return {"scores": [{"team_index": index, "score": score} for index, score in enumerate(scores)]}


class PublishTestCase(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.singles = make_queue("Tennis", "Singles", [1, 1])
        cls.doubles = make_queue("Tennis", "Doubles", [2, 2])
        cls.alice, cls.bob = make_user("alice"), make_user("bob")
        cls.carol, cls.dave = make_user("carol"), make_user("dave")
        cls.eve = make_user("eve")  # in no match

    def setUp(self):
        self.enterContext(live_updates_on())
        # What each user's sockets would get
        self.channels = {
            user: listen(user.pk)
            for user in (self.alice, self.bob, self.carol, self.dave, self.eve)
        }

    def received(self) -> dict:
        """What each user got since the last call, by username; users who got nothing are left out."""
        messages = {user.username: received(channel) for user, channel in self.channels.items()}
        return {username: got for username, got in messages.items() if got}

    def after_commit(self):
        """Runs the on-commit callbacks of the requests in this block, as a real commit would."""
        return self.captureOnCommitCallbacks(execute=True)


class QueueingTests(PublishTestCase):
    def setUp(self):
        super().setUp()
        self.client = csrf_client(self.alice)

    def join(self, queue):
        response = self.client.put(TICKET_URL, {"queue_id": queue.pk}, "application/json")
        self.assertEqual(response.status_code, 200)

    def test_starting_a_search(self):
        with self.after_commit():
            self.join(self.singles)

        # My other tabs and devices
        self.assertEqual(self.received(), {"alice": [MATCHMAKING_CHANGED]})

    def test_switching_queues(self):
        self.join(self.singles)
        self.received()

        with self.after_commit():
            self.join(self.doubles)

        self.assertEqual(self.received(), {"alice": [MATCHMAKING_CHANGED]})

    def test_resuming_a_paused_search(self):
        Ticket.objects.create(
            user=self.alice,
            queue=self.singles,
            upd_timestamp=timezone.now() - matchmaker.KEEP_ALIVE_TIME - timedelta(seconds=1),
        )

        with self.after_commit():
            self.join(self.singles)

        self.assertEqual(self.received(), {"alice": [MATCHMAKING_CHANGED]})

    def test_joining_the_active_search_again(self):
        # Only a heartbeat: nothing that the other tabs show changes
        self.join(self.singles)
        self.received()

        with self.after_commit():
            self.join(self.singles)

        self.assertEqual(self.received(), {})

    def test_stopping_a_search(self):
        self.join(self.singles)
        self.received()

        with self.after_commit():
            self.assertEqual(self.client.delete(TICKET_URL).status_code, 200)

        self.assertEqual(self.received(), {"alice": [MATCHMAKING_CHANGED]})

    def test_stopping_without_a_search(self):
        with self.after_commit():
            self.assertEqual(self.client.delete(TICKET_URL).status_code, 200)

        self.assertEqual(self.received(), {})

    def test_heartbeats_and_status(self):
        self.join(self.singles)
        self.received()

        with self.after_commit():
            self.assertEqual(self.client.post("/api/v1/matchmaking/heartbeat").status_code, 200)
            self.assertEqual(self.client.get("/api/v1/matchmaking/status").status_code, 200)

        self.assertEqual(self.received(), {})


class MatchTests(PublishTestCase):
    def setUp(self):
        super().setUp()
        self.match = make_match(self.doubles, [[self.alice, self.bob], [self.carol, self.dave]])
        self.url = f"/api/v1/matches/{self.match.pk}"

    def post(self, user, action: str, body: dict, status: int = 200):
        response = csrf_client(user).post(f"{self.url}{action}", body, "application/json")
        self.assertEqual(response.status_code, status, response.content)

    def assert_players_got(self, *messages):
        self.assertEqual(
            self.received(),
            {username: list(messages) for username in ("alice", "bob", "carol", "dave")},
        )

    def test_renaming_a_team(self):
        with self.after_commit():
            response = csrf_client(self.alice).put(
                f"{self.url}/team-name", {"name": "Aces"}, "application/json"
            )
            self.assertEqual(response.status_code, 200)

        # Every player, the other team too
        self.assert_players_got(match_changed(self.match.pk))

    def test_reporting(self):
        with self.after_commit():
            self.post(self.alice, "/scores", result(6, 3))

        self.assert_players_got(match_changed(self.match.pk))

    def test_confirming(self):
        self.post(self.alice, "/scores", result(6, 3))
        self.received()

        with self.after_commit():
            self.post(self.carol, "/scores/confirm", result(6, 3))

        self.assert_players_got(match_changed(self.match.pk))

    def test_the_last_confirmation(self):
        self.post(self.alice, "/scores", result(6, 3))
        for user in (self.bob, self.carol):
            self.post(user, "/scores/confirm", result(6, 3))
        self.received()

        with self.after_commit():
            self.post(self.dave, "/scores/confirm", result(6, 3))

        # The match concluded, so each player's current match moves on
        self.assert_players_got(MATCHMAKING_CHANGED, match_changed(self.match.pk))

    def test_confirming_a_concluded_match_again(self):
        self.post(self.alice, "/scores", result(6, 3))
        for user in (self.bob, self.carol, self.dave):
            self.post(user, "/scores/confirm", result(6, 3))
        self.received()

        with self.after_commit():
            self.post(self.dave, "/scores/confirm", result(6, 3))

        self.assertEqual(self.received(), {})

    def test_rejecting(self):
        self.post(self.alice, "/scores", result(6, 3))
        self.received()

        with self.after_commit():
            self.post(self.carol, "/scores/reject", result(6, 3))

        self.assert_players_got(match_changed(self.match.pk))

    def test_a_conflict_changes_and_publishes_nothing(self):
        self.post(self.alice, "/scores", result(6, 3))
        self.received()

        with self.after_commit():
            # The scores changed since Carol loaded the match
            self.post(self.carol, "/scores/confirm", result(3, 6), status=409)

        self.assertEqual(self.received(), {})

    def test_a_rolled_back_change_publishes_nothing(self):
        with self.after_commit() as callbacks, transaction.atomic():
            match, scores, mine = scoring.get_match_for_participant(
                self.alice, self.match.pk, for_update=True
            )
            scoring.rename_team(match, scores, mine, "Rolled back")
            transaction.set_rollback(True)

        self.assertEqual(callbacks, [])
        self.assertEqual(self.received(), {})


class MatchmakerTests(PublishTestCase):
    def test_a_new_match(self):
        now = timezone.now()
        for user in (self.alice, self.bob, self.eve):
            Ticket.objects.create(user=user, queue=self.singles, timestamp=now, upd_timestamp=now)

        with self.after_commit():
            [match] = matchmaker.tick()

        players = set(match.score_set.values_list("user__username", flat=True))
        self.assertEqual(len(players), 2)
        self.assertEqual(self.received(), dict.fromkeys(players, [MATCHMAKING_CHANGED]))

    def test_no_match(self):
        now = timezone.now()
        Ticket.objects.create(user=self.alice, queue=self.singles, timestamp=now, upd_timestamp=now)

        with self.after_commit():
            self.assertEqual(matchmaker.tick(), [])

        self.assertEqual(self.received(), {})

    def test_expired_tickets(self):
        long_ago = timezone.now() - matchmaker.TICKET_EXPIRY - timedelta(minutes=1)
        for user in (self.alice, self.bob):
            Ticket.objects.create(user=user, queue=self.singles, upd_timestamp=long_ago)
        Ticket.objects.create(user=self.carol, queue=self.singles)

        with self.after_commit():
            matchmaker.expire_tickets()

        self.assertEqual(
            self.received(), {"alice": [MATCHMAKING_CHANGED], "bob": [MATCHMAKING_CHANGED]}
        )


class LogoutTests(PublishTestCase):
    def test_closes_the_sessions_sockets(self):
        client = csrf_client(self.alice)
        session_key = client.cookies[settings.SESSION_COOKIE_NAME].value

        with self.after_commit():
            self.assertEqual(client.post("/api/v1/auth/logout").status_code, 204)

        self.assertEqual(
            self.received(),
            {"alice": [{"type": "live.session_ended", "session": session_hash(session_key)}]},
        )

    def test_logging_out_without_a_session(self):
        with self.after_commit():
            self.assertEqual(csrf_client().post("/api/v1/auth/logout").status_code, 204)

        self.assertEqual(self.received(), {})


class FailureTests(PublishTestCase):
    def test_a_failing_layer_never_fails_the_request(self):
        with (
            mock.patch.object(
                InMemoryChannelLayer, "group_send", side_effect=ConnectionError("Redis is down")
            ),
            self.assertLogs(publish.logger, "WARNING") as logs,
            self.after_commit(),
        ):
            response = csrf_client(self.alice).put(
                TICKET_URL, {"queue_id": self.singles.pk}, "application/json"
            )

        self.assertEqual(response.status_code, 200)
        self.assertIn("pages fall back to polling", logs.output[0])

    def test_a_hanging_layer_is_given_up_on(self):
        async def hang(*args, **kwargs):
            await asyncio.sleep(10)

        with (
            mock.patch.object(publish, "SEND_TIMEOUT", 0.05),
            mock.patch.object(InMemoryChannelLayer, "group_send", hang),
            self.assertLogs(publish.logger, "WARNING"),
            self.after_commit(),
        ):
            live.notify_matchmaking([self.alice.pk])

    def test_duplicates_are_sent_once(self):
        with self.after_commit():
            live.notify_match(7, [self.alice.pk, self.bob.pk, self.alice.pk])

        self.assertEqual(self.received(), {"alice": [match_changed(7)], "bob": [match_changed(7)]})


@override_settings(CHANNEL_LAYERS={})
class LiveUpdatesOffTests(TestCase):
    def test_nothing_is_scheduled(self):
        with self.captureOnCommitCallbacks() as callbacks:
            live.notify_matchmaking([1])
            live.notify_match(2, [1])
            live.notify_session_ended(1, "key")

        self.assertEqual(callbacks, [])
