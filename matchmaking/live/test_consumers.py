from datetime import timedelta
from importlib import import_module
from unittest import mock

from asgiref.sync import async_to_sync
from channels.layers import get_channel_layer
from django.conf import settings
from django.contrib.sessions.models import Session
from django.test import Client, TestCase, override_settings
from django.utils import timezone

from matchmaking.api.testing import make_user
from matchmaking.live import consumers
from matchmaking.live.auth import session_user
from matchmaking.live.events import CloseCode, LiveMatchChanged
from matchmaking.live.publish import session_hash, user_group
from matchmaking.live.testing import LiveClient, live_updates_on


def session_cookie(user, **settings_overrides) -> dict[str, str]:
    """A new session of `user`'s, as the cookie a browser would send."""
    client = Client()
    with override_settings(**settings_overrides):
        client.force_login(user)
    return {settings.SESSION_COOKIE_NAME: client.cookies[settings.SESSION_COOKIE_NAME].value}


def event(message) -> dict:
    """A message for a user's group, as `matchmaking.live.publish` sends it."""
    return {"type": "live.event", "event": message.model_dump()}


class LiveConsumerTestCase(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.alice, cls.bob = make_user("alice"), make_user("bob")

    def setUp(self):
        self.enterContext(live_updates_on())
        # Sessions are made here: the ORM can't run inside the async tests
        self.cookies = session_cookie(self.alice)

    async def hello(self, live: LiveClient) -> dict:
        self.assertTrue(await live.connect())
        hello = await live.receive_json()
        self.assertEqual(hello["type"], "hello")
        return hello


class ConnectTests(LiveConsumerTestCase):
    async def test_hello_after_joining_the_users_group(self):
        async with LiveClient(cookies=self.cookies) as live:
            self.assertTrue(await live.connect())
            hello = await live.receive_json()
            self.assertEqual(
                hello,
                {
                    "type": "hello",
                    "protocol": 1,
                    "user_id": self.alice.pk,
                    "ping_interval": settings.LIVE_PING_INTERVAL,
                    "keepalive": False,
                },
            )
            self.assertEqual(len(get_channel_layer().groups[user_group(self.alice.pk)]), 1)
            self.assertTrue(await live.receive_nothing())

    async def test_without_a_session(self):
        async with LiveClient() as live:
            # Accepted first, so that the browser sees the code
            self.assertTrue(await live.connect())
            self.assertEqual(await live.receive_close(), CloseCode.UNAUTHORIZED)

    async def test_with_an_unknown_session(self):
        async with LiveClient(cookies={settings.SESSION_COOKIE_NAME: "x" * 32}) as live:
            self.assertTrue(await live.connect())
            self.assertEqual(await live.receive_close(), CloseCode.UNAUTHORIZED)

    # The next tests are sync, with an async part: they use the ORM around it

    def test_with_an_expired_session(self):
        Session.objects.update(expire_date=timezone.now() - timedelta(seconds=1))

        async def connect():
            async with LiveClient(cookies=self.cookies) as live:
                self.assertTrue(await live.connect())
                self.assertEqual(await live.receive_close(), CloseCode.UNAUTHORIZED)

        async_to_sync(connect)()

    def test_with_an_inactive_user(self):
        self.alice.is_active = False
        self.alice.save()

        async def connect():
            async with LiveClient(cookies=self.cookies) as live:
                self.assertTrue(await live.connect())
                self.assertEqual(await live.receive_close(), CloseCode.UNAUTHORIZED)

        async_to_sync(connect)()

    def test_after_a_password_change(self):
        # Changing the password ends the user's other sessions
        self.alice.set_password("Another-password-1")
        self.alice.save()

        async def connect():
            async with LiveClient(cookies=self.cookies) as live:
                self.assertTrue(await live.connect())
                self.assertEqual(await live.receive_close(), CloseCode.UNAUTHORIZED)

        async_to_sync(connect)()

    @override_settings(SECRET_KEY="new-key", SECRET_KEY_FALLBACKS=["old-key"])
    def test_a_session_from_before_a_key_rotation(self):
        # Channels' AuthMiddlewareStack would flush this session, and sign the
        # user out of the whole site
        cookies = session_cookie(self.alice, SECRET_KEY="old-key")
        stored = Session.objects.get(pk=cookies[settings.SESSION_COOKIE_NAME])

        async def connect():
            async with LiveClient(cookies=cookies) as live:
                hello = await self.hello(live)
                self.assertEqual(hello["user_id"], self.alice.pk)

        async_to_sync(connect)()
        after = Session.objects.get(pk=stored.pk)
        self.assertEqual(
            (after.session_key, after.session_data, after.expire_date),
            (stored.session_key, stored.session_data, stored.expire_date),
        )

    @override_settings(CHANNEL_LAYERS={})
    async def test_live_updates_off(self):
        async with LiveClient(cookies=self.cookies) as live:
            self.assertTrue(await live.connect())
            self.assertEqual(await live.receive_close(), CloseCode.PUSH_DISABLED)

    async def test_unknown_path(self):
        for path in ["/ws/v1/nope", "/ws/v2/live", "/"]:
            with self.subTest(path=path):
                async with LiveClient(path, cookies=self.cookies) as live:
                    self.assertTrue(await live.connect())
                    self.assertEqual(await live.receive_close(), CloseCode.NOT_FOUND)


class PingTests(LiveConsumerTestCase):
    @override_settings(LIVE_PING_INTERVAL=0.05)
    async def test_pings_and_joins_the_group_again(self):
        layer = get_channel_layer()
        with mock.patch.object(layer, "group_add", wraps=layer.group_add) as group_add:
            async with LiveClient(cookies=self.cookies) as live:
                hello = await self.hello(live)
                self.assertEqual(hello["ping_interval"], 0.05)
                for pings in (1, 2):
                    self.assertEqual(await live.receive_json(), {"type": "ping"})
                    # Once on connecting, then with each ping
                    self.assertEqual(group_add.await_count, 1 + pings)
                group_add.assert_awaited_with(user_group(self.alice.pk), mock.ANY)

    @override_settings(LIVE_MAX_AGE=0.1)
    async def test_closes_at_the_maximum_age(self):
        with mock.patch.object(consumers, "MAX_AGE_JITTER", 0):
            async with LiveClient(cookies=self.cookies) as live:
                await self.hello(live)
                self.assertEqual(await live.receive_close(), CloseCode.RECONNECT)

    async def test_the_maximum_age_varies(self):
        with mock.patch.object(consumers.random, "uniform", return_value=0) as uniform:
            async with LiveClient(cookies=self.cookies) as live:
                await self.hello(live)
        uniform.assert_called_once_with(0, consumers.MAX_AGE_JITTER)

    @override_settings(LIVE_PING_INTERVAL=0.05)
    async def test_a_failing_layer_closes_the_socket(self):
        layer = get_channel_layer()
        async with LiveClient(cookies=self.cookies) as live:
            await self.hello(live)
            with (
                mock.patch.object(layer, "group_add", side_effect=ConnectionError("Redis")),
                self.assertLogs(consumers.logger, "WARNING"),
            ):
                self.assertEqual(await live.receive_close(), consumers.INTERNAL_ERROR)

    async def test_ignores_what_the_app_sends(self):
        async with LiveClient(cookies=self.cookies) as live:
            await self.hello(live)
            await live.send_json({"type": "pong"})
            await live.send_json({"type": "subscribe", "match_id": 1})
            await live.send_text("not JSON")
            await live.send_bytes(b"\x00\x01")
            self.assertTrue(await live.receive_nothing())
            # Still open, and still forwarding
            await get_channel_layer().group_send(
                user_group(self.alice.pk), event(LiveMatchChanged(match_id=7))
            )
            self.assertEqual(await live.receive_json(), {"type": "match.changed", "match_id": 7})


class GroupTests(LiveConsumerTestCase):
    def setUp(self):
        super().setUp()
        self.second_cookies = session_cookie(self.alice)
        self.bob_cookies = session_cookie(self.bob)

    async def test_events_reach_the_users_sockets_only(self):
        async with (
            LiveClient(cookies=self.cookies) as first,
            LiveClient(cookies=self.second_cookies) as second,
            LiveClient(cookies=self.bob_cookies) as bob,
        ):
            for live in (first, second, bob):
                await self.hello(live)

            await get_channel_layer().group_send(
                user_group(self.alice.pk), event(LiveMatchChanged(match_id=3))
            )

            for live in (first, second):
                self.assertEqual(
                    await live.receive_json(), {"type": "match.changed", "match_id": 3}
                )
            self.assertTrue(await bob.receive_nothing())

    async def test_disconnecting_leaves_the_group(self):
        layer = get_channel_layer()
        group = user_group(self.alice.pk)
        async with LiveClient(cookies=self.cookies) as live:
            await self.hello(live)
            self.assertEqual(len(layer.groups[group]), 1)
            await live.disconnect()
        self.assertFalse(layer.groups.get(group))

    async def test_the_sessions_logout_closes_its_sockets(self):
        message = {"type": "live.session_ended", "session": session_hash(self.cookies["sessionid"])}
        async with (
            LiveClient(cookies=self.cookies) as ended,
            LiveClient(cookies=self.second_cookies) as other_session,
        ):
            await self.hello(ended)
            await self.hello(other_session)

            await get_channel_layer().group_send(user_group(self.alice.pk), message)

            self.assertEqual(await ended.receive_close(), CloseCode.UNAUTHORIZED)
            self.assertTrue(await other_session.receive_nothing())


class SessionHashTests(TestCase):
    def test_never_the_session_key(self):
        key = "k" * 32
        self.assertEqual(len(session_hash(key)), 32)
        self.assertNotIn(key, session_hash(key))
        self.assertEqual(session_hash(key), session_hash(key))
        self.assertNotEqual(session_hash(key), session_hash("j" * 32))


class SessionUserTests(TestCase):
    """The parts of `session_user()` that the sockets can't reach."""

    @classmethod
    def setUpTestData(cls):
        cls.alice = make_user("alice")

    def session(self, **data) -> str:
        store = import_module(settings.SESSION_ENGINE).SessionStore()
        store.update(data)
        store.create()
        return store.session_key

    def test_an_unknown_backend(self):
        key = self.session(
            _auth_user_id=str(self.alice.pk),
            _auth_user_backend="somewhere.else.Backend",
            _auth_user_hash=self.alice.get_session_auth_hash(),
        )
        self.assertIsNone(session_user(key))

    def test_an_invalid_user_id(self):
        key = self.session(
            _auth_user_id="not a number",
            _auth_user_backend="django.contrib.auth.backends.ModelBackend",
            _auth_user_hash=self.alice.get_session_auth_hash(),
        )
        self.assertIsNone(session_user(key))

    def test_no_hash(self):
        key = self.session(
            _auth_user_id=str(self.alice.pk),
            _auth_user_backend="django.contrib.auth.backends.ModelBackend",
        )
        self.assertIsNone(session_user(key))

    def test_a_valid_session(self):
        key = self.session(
            _auth_user_id=str(self.alice.pk),
            _auth_user_backend="django.contrib.auth.backends.ModelBackend",
            _auth_user_hash=self.alice.get_session_auth_hash(),
        )
        self.assertEqual(session_user(key), self.alice)
