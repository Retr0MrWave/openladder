import threading
import time
from http import HTTPStatus
from unittest import mock

import redis
import time_machine
from django.core.cache import cache
from django.test import RequestFactory, SimpleTestCase, TestCase, override_settings

from matchmaking.api import throttling
from matchmaking.api.testing import csrf_client, make_queue, make_user
from matchmaking.api.throttling import FixedWindowThrottle, client_ip, parse_rate

LOGIN_URL = "/api/v1/auth/login"
REGISTER_URL = "/api/v1/auth/register"
PASSWORD = "Test-password-1"
TOO_MANY_REQUESTS = {"code": "too_many_requests", "detail": "Too many requests."}

# Small limits, so the tests hash few passwords
RATES = override_settings(THROTTLE_RATES={"login": "3/minute", "register": "2/hour"})
# The start of a minute, so that a test's requests share one window
START = 1_800_000_000 - 1_800_000_000 % 3600


class ParseRateTests(SimpleTestCase):
    def test_rates(self):
        self.assertEqual(parse_rate("30/minute"), (30, 60))
        self.assertEqual(parse_rate("60/hour"), (60, 3600))
        self.assertEqual(parse_rate("5/second"), (5, 1))
        self.assertEqual(parse_rate(" 1000/day "), (1000, 86400))

    def test_other_forms(self):
        # Ninja's and DRF's units, plurals, and a number of units as in Ninja
        for rate, parsed in [
            ("30/min", (30, 60)),
            ("30/m", (30, 60)),
            ("30/minutes", (30, 60)),
            ("30/Minute", (30, 60)),
            ("5/s", (5, 1)),
            ("5/sec", (5, 1)),
            ("60/h", (60, 3600)),
            ("10/days", (10, 86400)),
            ("5/10m", (5, 600)),
            ("5/10minutes", (5, 600)),
        ]:
            with self.subTest(rate=rate):
                self.assertEqual(parse_rate(rate), parsed)

    def test_invalid_rates(self):
        for rate in [
            "",
            "30",
            "30/",
            "30/10",
            "30/minnute",
            "30/0m",
            "30/ minute",
            "thirty/minute",
            "-1/minute",
            "30/-1m",
        ]:
            with self.subTest(rate=rate), self.assertRaises(ValueError):
                parse_rate(rate)


class ClientIpTests(SimpleTestCase):
    def ip(self, remote_addr: str | None, **headers) -> str:
        request = RequestFactory().get("/", **headers)
        if remote_addr is None:
            del request.META["REMOTE_ADDR"]
        else:
            request.META["REMOTE_ADDR"] = remote_addr
        return client_ip(request)

    def test_ipv4(self):
        self.assertEqual(self.ip("203.0.113.7"), "203.0.113.7")

    def test_ipv6_counts_as_its_64(self):
        self.assertEqual(self.ip("2001:db8:1:2:aaaa::1"), "2001:db8:1:2::/64")
        self.assertEqual(self.ip("2001:db8:1:2:bbbb::9"), "2001:db8:1:2::/64")
        self.assertEqual(self.ip("2001:db8:1:3::1"), "2001:db8:1:3::/64")

    def test_ipv4_mapped_ipv6(self):
        # Every IPv4 client of a dual-stack socket would otherwise share one /64
        self.assertEqual(self.ip("::ffff:203.0.113.7"), "203.0.113.7")

    def test_x_forwarded_for_is_ignored(self):
        # uvicorn applies a trusted proxy's header to REMOTE_ADDR; the header itself is the client's
        self.assertEqual(self.ip("203.0.113.7", HTTP_X_FORWARDED_FOR="198.51.100.1"), "203.0.113.7")

    def test_not_an_address(self):
        for remote_addr in [None, "", "unix:/run/openladder.sock"]:
            with self.subTest(remote_addr=remote_addr):
                self.assertEqual(self.ip(remote_addr), "unknown")


@RATES
@time_machine.travel(START + 5, tick=False)
class LoginThrottleTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.alice = make_user("alice", PASSWORD)

    def log_in(self, client=None, password=PASSWORD, **extra):
        client = client or csrf_client()
        return client.post(
            LOGIN_URL, {"username": "alice", "password": password}, "application/json", **extra
        )

    def assertThrottled(self, response, retry_after: str = "55"):
        self.assertEqual(response.status_code, HTTPStatus.TOO_MANY_REQUESTS)
        self.assertEqual(response.json(), TOO_MANY_REQUESTS)
        self.assertEqual(response["Retry-After"], retry_after)

    def test_limit_per_address(self):
        for password in [PASSWORD, "wrong", PASSWORD]:
            self.assertNotEqual(
                self.log_in(password=password).status_code, HTTPStatus.TOO_MANY_REQUESTS
            )
        self.assertThrottled(self.log_in())

    def test_other_addresses_are_unaffected(self):
        for _ in range(4):
            self.log_in(REMOTE_ADDR="203.0.113.7")
        self.assertThrottled(self.log_in(REMOTE_ADDR="203.0.113.7"))
        self.assertEqual(self.log_in(REMOTE_ADDR="203.0.113.8").status_code, HTTPStatus.OK)

    def test_forwarded_for_doesnt_change_the_address(self):
        # Only uvicorn applies the header, and only from a trusted proxy
        for number in range(3):
            self.log_in(HTTP_X_FORWARDED_FOR=f"198.51.100.{number}")
        self.assertThrottled(self.log_in(HTTP_X_FORWARDED_FOR="198.51.100.99"))

    def test_ipv6_addresses_in_one_64_share_a_count(self):
        for number in range(3):
            self.log_in(REMOTE_ADDR=f"2001:db8:1:2::{number}")
        self.assertThrottled(self.log_in(REMOTE_ADDR="2001:db8:1:2:ffff::1"))
        self.assertEqual(self.log_in(REMOTE_ADDR="2001:db8:1:3::1").status_code, HTTPStatus.OK)

    def test_logged_in_callers_are_limited_too(self):
        # Logging in also switches accounts
        client = csrf_client(make_user("bob"))
        for _ in range(3):
            self.log_in(client)
        self.assertThrottled(self.log_in(client))

    def test_requests_without_csrf_token_dont_count(self):
        for _ in range(5):
            response = self.log_in(HTTP_X_CSRFTOKEN="")
            self.assertEqual(response.status_code, HTTPStatus.FORBIDDEN)
            self.assertEqual(response.json()["code"], "csrf_failed")
        self.assertEqual(self.log_in().status_code, HTTPStatus.OK)

    def test_invalid_bodies_count(self):
        # Throttles run before the body is read
        client = csrf_client()
        for _ in range(3):
            response = client.post(LOGIN_URL, {}, "application/json")
            self.assertEqual(response.status_code, HTTPStatus.UNPROCESSABLE_CONTENT)
        self.assertThrottled(self.log_in(client))

    def test_window_resets(self):
        for _ in range(3):
            self.log_in()
        self.assertThrottled(self.log_in())
        with time_machine.travel(START + 59, tick=False):
            self.assertThrottled(self.log_in(), retry_after="1")
        with time_machine.travel(START + 60, tick=False):
            self.assertEqual(self.log_in().status_code, HTTPStatus.OK)

    def test_retry_after_rounds_up(self):
        for _ in range(3):
            self.log_in()
        with time_machine.travel(START + 30.5, tick=False):
            self.assertThrottled(self.log_in(), retry_after="30")

    def test_registration_has_its_own_count(self):
        for _ in range(3):
            self.log_in()
        response = csrf_client().post(
            REGISTER_URL, {"username": "carol", "password": PASSWORD}, "application/json"
        )
        self.assertEqual(response.status_code, HTTPStatus.CREATED)

    def test_other_endpoints_are_not_limited(self):
        client = csrf_client(self.alice)
        queue = make_queue()
        for _ in range(3):
            self.log_in()
        for _ in range(5):
            self.assertEqual(client.get("/api/v1/me").status_code, HTTPStatus.OK)
            self.assertEqual(client.get("/api/v1/games").status_code, HTTPStatus.OK)
            response = client.put(
                "/api/v1/matchmaking/ticket", {"queue_id": queue.pk}, "application/json"
            )
            self.assertEqual(response.status_code, HTTPStatus.OK)
            self.assertEqual(
                client.post("/api/v1/matchmaking/heartbeat").status_code, HTTPStatus.OK
            )
        self.assertEqual(client.post("/api/v1/auth/logout").status_code, HTTPStatus.NO_CONTENT)

    def test_rates_follow_the_settings(self):
        with override_settings(THROTTLE_RATES={"login": "1/second", "register": "2/hour"}):
            self.assertEqual(self.log_in().status_code, HTTPStatus.OK)
            self.assertThrottled(self.log_in(), retry_after="1")


@RATES
@time_machine.travel(START + 5, tick=False)
class RegisterThrottleTests(TestCase):
    def register(self, username: str):
        return csrf_client().post(
            REGISTER_URL, {"username": username, "password": PASSWORD}, "application/json"
        )

    def test_limit_per_address(self):
        # Failed registrations count too
        self.assertEqual(self.register("").status_code, HTTPStatus.UNPROCESSABLE_CONTENT)
        self.assertEqual(self.register("carol").status_code, HTTPStatus.CREATED)
        response = self.register("dave")
        self.assertEqual(response.status_code, HTTPStatus.TOO_MANY_REQUESTS)
        self.assertEqual(response.json(), TOO_MANY_REQUESTS)
        self.assertEqual(response["Retry-After"], str(3600 - 5))


@RATES
@time_machine.travel(START + 5, tick=False)
class ConcurrencyTests(SimpleTestCase):
    def test_never_more_than_the_limit(self):
        # One throttle serves every request to its endpoint, concurrently too
        throttle = FixedWindowThrottle("login")
        request = RequestFactory().post(LOGIN_URL, REMOTE_ADDR="203.0.113.7")
        results = []
        barrier = threading.Barrier(20)

        def attempt():
            barrier.wait()
            results.append(throttle.allow_request(request))

        threads = [threading.Thread(target=attempt) for _ in range(20)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()
        self.assertEqual(sorted(results), [False] * 17 + [True] * 3)

    def test_key_expired_between_add_and_incr(self):
        # Its window just ended: a new one starts
        throttle = FixedWindowThrottle("login")
        request = RequestFactory().post(LOGIN_URL)
        with mock.patch.object(cache, "incr", side_effect=ValueError("Key not found")):
            self.assertTrue(throttle.allow_request(request))


@RATES
@time_machine.travel(START + 5, tick=False)
class FailOpenTests(TestCase):
    """With the cache down (Redis), logins and registrations work, without limits."""

    @classmethod
    def setUpTestData(cls):
        cls.alice = make_user("alice", PASSWORD)

    def setUp(self):
        self.enterContext(
            mock.patch.object(cache, "add", side_effect=redis.ConnectionError("Connection refused"))
        )
        self.enterContext(mock.patch.object(throttling, "_last_warning", float("-inf")))

    def test_requests_go_through(self):
        client = csrf_client()
        with self.assertLogs(throttling.logger, "WARNING") as logs:
            for password, status in [(PASSWORD, HTTPStatus.OK), ("wrong", HTTPStatus.BAD_REQUEST)]:
                for _ in range(3):
                    response = client.post(
                        LOGIN_URL, {"username": "alice", "password": password}, "application/json"
                    )
                    self.assertEqual(response.status_code, status)
            response = client.post(
                REGISTER_URL, {"username": "carol", "password": PASSWORD}, "application/json"
            )
            self.assertEqual(response.status_code, HTTPStatus.CREATED)
        # Once, not for every request
        [record] = logs.records
        self.assertIn("Rate limits are off", record.getMessage())
        self.assertIsInstance(record.exc_info[1], redis.ConnectionError)

    def test_warns_again_after_a_minute(self):
        throttle = FixedWindowThrottle("login")
        request = RequestFactory().post(LOGIN_URL)
        with self.assertLogs(throttling.logger, "WARNING") as logs:
            with mock.patch.object(time, "monotonic", return_value=1000.0):
                throttle.allow_request(request)
                throttle.allow_request(request)
            with mock.patch.object(time, "monotonic", return_value=1059.0):
                throttle.allow_request(request)
            with mock.patch.object(time, "monotonic", return_value=1060.0):
                throttle.allow_request(request)
        self.assertEqual(len(logs.records), 2)


@override_settings(THROTTLE_RATES={"login": "30/minnute", "register": "60/hour"})
class InvalidRateTests(TestCase):
    """
    A typo in a rate, which `manage.py check` reports (openladder.E003): logins
    go through, without a limit, rather than fail.
    """

    @classmethod
    def setUpTestData(cls):
        cls.alice = make_user("alice", PASSWORD)

    def setUp(self):
        self.enterContext(mock.patch.object(throttling, "_last_warning", float("-inf")))

    def test_logins_go_through(self):
        client = csrf_client()
        with self.assertLogs(throttling.logger, "WARNING") as logs:
            for password, status in [("wrong", HTTPStatus.BAD_REQUEST), (PASSWORD, HTTPStatus.OK)]:
                for _ in range(2):
                    response = client.post(
                        LOGIN_URL, {"username": "alice", "password": password}, "application/json"
                    )
                    self.assertEqual(response.status_code, status)
        [record] = logs.records
        self.assertIn(
            "Rate limits are off: THROTTLE_RATES['login'] is invalid", record.getMessage()
        )

    def test_other_scopes_are_still_limited(self):
        client = csrf_client()
        with override_settings(THROTTLE_RATES={"login": "30/minnute", "register": "1/hour"}):
            response = client.post(
                REGISTER_URL, {"username": "carol", "password": PASSWORD}, "application/json"
            )
            self.assertEqual(response.status_code, HTTPStatus.CREATED)
            response = client.post(
                REGISTER_URL, {"username": "dave", "password": PASSWORD}, "application/json"
            )
            self.assertEqual(response.status_code, HTTPStatus.TOO_MANY_REQUESTS)
