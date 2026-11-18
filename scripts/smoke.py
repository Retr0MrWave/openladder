# /// script
# requires-python = ">=3.14"
# dependencies = ["websockets>=17.4"]
# ///
"""
An end-to-end check of a running OpenLadder: two new players play a 1v1
through /api/v1, against the real web server and the matchmaker process,
and one of them follows it over the live-updates socket.

    uv run scripts/smoke.py http://127.0.0.1:8000
    uv run scripts/smoke.py http://127.0.0.1:8000 --forwarded-proto https --require-push
    uv run scripts/smoke.py https://localhost --insecure --check-throttle 5

The server needs the app's build (`pnpm --dir frontend build`), a queue whose
format is 1v1 (`manage.py seed_demo` makes one), and `manage.py
run_matchmaker` running next to it. Each run registers two new users,
`smoke-<hex>-a` and `-b`, who play one match, so the script can run again and
again against one database. The users and their match stay, so run it in CI,
in development or on staging, never against a production database.

`--forwarded-proto https` sends `X-Forwarded-Proto: https`, which uvicorn
trusts from 127.0.0.1, so a production-mode server without a proxy in front
treats the requests as HTTPS (no redirect to https://, `Secure` cookies).
`--insecure` accepts a certificate the system doesn't trust, such as a local
proxy's.

The live-updates steps open /ws/v1/live as the second player, before the
search. The matchmaker's "match found" must then arrive over it within
seconds: it comes from another process, so this shows that Redis carries
it. A server without Redis closes the socket with 4503, and these steps are
skipped, unless `--require-push` makes that a failure.

`--check-throttle N` adds a last step for a server whose login limit is N per
minute (`OPENLADDER_THROTTLE_LOGIN=N/minute`): failed logins, each claiming
another address in `X-Forwarded-For`, must still get 429 after N, because only
the proxy in front decides the client's address. Run it through that proxy,
such as the Docker Compose setup's Caddy: without one, uvicorn trusts the
header from 127.0.0.1 and the script picks its own address. The step waits for
the next minute once, to count a whole window, and leaves this address unable
to log in until the minute after.

Each step prints a line. A failed step prints the request and the response
instead, and the script exits with status 1.
"""

import argparse
import contextlib
import itertools
import json
import re
import secrets
import ssl
import sys
import time
import urllib.error
import urllib.request
from dataclasses import dataclass, field
from http.cookies import SimpleCookie
from typing import Any
from urllib.parse import urlsplit

from websockets.exceptions import ConnectionClosed, InvalidStatus
from websockets.sync.client import ClientConnection
from websockets.sync.client import connect as connect_socket

# A request that takes longer than this has failed
REQUEST_TIMEOUT = 30
# How often the players send heartbeats while they wait for their match
HEARTBEAT_INTERVAL = 2
# How long a live update may take to arrive
LIVE_TIMEOUT = 5
# The live-updates socket's close codes (matchmaking/live/events.py)
UNAUTHORIZED = 4401
PUSH_DISABLED = 4503


@dataclass
class Response:
    method: str
    url: str
    status: int
    headers: Any  # http.client.HTTPMessage
    body: bytes

    @property
    def text(self) -> str:
        return self.body.decode(errors="replace")

    def header(self, name: str) -> str:
        return self.headers.get(name, "")

    def json(self) -> Any:
        try:
            return json.loads(self.body)
        except ValueError:
            raise StepFailed("The response isn't JSON", self) from None

    def describe(self) -> str:
        headers = "".join(f"  {name}: {value}\n" for name, value in self.headers.items())
        body = self.text if len(self.text) <= 2000 else f"{self.text[:2000]}… (cut)"
        return f"{self.method} {self.url}\n-> {self.status}\n{headers}\n{body}"


class StepFailed(Exception):
    """A step's check failed, with the response it was about, if any."""

    def __init__(self, message: str, response: Response | None = None):
        super().__init__(message)
        self.response = response


class NoRedirects(urllib.request.HTTPRedirectHandler):
    """Redirects come back as responses, so steps can check them."""

    def redirect_request(self, *args, **kwargs):
        return None


@dataclass
class Client:
    """
    One browser: its own cookies, which it sends whatever the scheme, so
    `Secure` cookies work over the plain-HTTP hop of `--forwarded-proto`.
    """

    base: str
    forwarded_proto: str | None
    insecure: bool
    cookies: dict[str, str] = field(default_factory=dict)

    def __post_init__(self):
        handlers: list[urllib.request.BaseHandler] = [NoRedirects()]
        self.ssl_context = ssl.create_default_context()
        if self.insecure:
            self.ssl_context.check_hostname = False
            self.ssl_context.verify_mode = ssl.CERT_NONE
            handlers.append(urllib.request.HTTPSHandler(context=self.ssl_context))
        self.opener = urllib.request.build_opener(*handlers)
        parts = urlsplit(self.base)
        self.origin = f"{self.forwarded_proto or parts.scheme}://{parts.netloc}"

    def request(
        self,
        method: str,
        path: str,
        body: Any = None,
        *,
        csrf: bool = True,
        headers: dict[str, str] | None = None,
    ) -> Response:
        url = self.base + path
        sent = dict(headers or {})
        if self.forwarded_proto:
            sent["X-Forwarded-Proto"] = self.forwarded_proto
        if method not in ("GET", "HEAD"):
            # What a browser sends, and what Django's CSRF check compares
            sent["Origin"] = self.origin
            if csrf and "csrftoken" in self.cookies:
                sent["X-CSRFToken"] = self.cookies["csrftoken"]
        if self.cookies:
            sent["Cookie"] = "; ".join(f"{name}={value}" for name, value in self.cookies.items())
        data = None
        if body is not None:
            data = json.dumps(body).encode()
            sent["Content-Type"] = "application/json"
        request = urllib.request.Request(url, data=data, headers=sent, method=method)
        try:
            with self.opener.open(request, timeout=REQUEST_TIMEOUT) as raw:
                response = Response(method, url, raw.status, raw.headers, raw.read())
        except urllib.error.HTTPError as error:
            response = Response(method, url, error.code, error.headers, error.read())
        except OSError as error:
            raise StepFailed(f"{method} {url} failed: {error}") from None
        self.store_cookies(response)
        return response

    def store_cookies(self, response: Response) -> None:
        for header in response.headers.get_all("Set-Cookie") or []:
            for name, morsel in SimpleCookie(header).items():
                if morsel.value and morsel["max-age"] != "0":
                    self.cookies[name] = morsel.value
                else:
                    self.cookies.pop(name, None)

    def get(self, path: str, **kwargs) -> Response:
        return self.request("GET", path, **kwargs)

    def post(self, path: str, body: Any = None, **kwargs) -> Response:
        return self.request("POST", path, body, **kwargs)

    def put(self, path: str, body: Any = None, **kwargs) -> Response:
        return self.request("PUT", path, body, **kwargs)

    def live(self, origin: str | None = None) -> ClientConnection:
        """
        Opens the live-updates socket as this browser's page would: with its
        cookies and its origin, unless `origin` says otherwise. Use it as a
        context manager. Raises `InvalidStatus` if the server refuses the
        handshake.
        """
        parts = urlsplit(self.base)
        headers = {}
        if self.forwarded_proto:
            headers["X-Forwarded-Proto"] = self.forwarded_proto
        if self.cookies:
            headers["Cookie"] = "; ".join(f"{name}={value}" for name, value in self.cookies.items())
        secure = parts.scheme == "https"
        return connect_socket(
            f"{'wss' if secure else 'ws'}://{parts.netloc}/ws/v1/live",
            origin=origin or self.origin,
            additional_headers=headers,
            ssl=self.ssl_context if secure else None,
            proxy=None,
            open_timeout=REQUEST_TIMEOUT,
            close_timeout=2,
        )


class SocketClosed(Exception):
    def __init__(self, code: int | None):
        super().__init__(f"The live-updates socket closed with {code}")
        self.code = code


@dataclass
class LiveSocket:
    """An open live-updates socket, which reads the server's messages."""

    connection: ClientConnection

    def receive(self, timeout: float = LIVE_TIMEOUT) -> dict | None:
        """
        The next message other than a ping, or None if none comes in time.
        Raises `SocketClosed` if the server closes the socket.
        """
        deadline = time.monotonic() + timeout
        while (left := deadline - time.monotonic()) > 0:
            try:
                message = json.loads(self.connection.recv(timeout=left))
            except TimeoutError:
                return None
            except ConnectionClosed as closed:
                raise SocketClosed(closed.rcvd.code if closed.rcvd else None) from None
            if message.get("type") != "ping":
                return message
        return None

    def expect(self, *wanted: dict) -> None:
        """
        Reads until each of `wanted` has arrived, in any order, each within
        LIVE_TIMEOUT of the message before. Other messages may come between.
        """
        missing, seen = list(wanted), []
        while missing:
            try:
                message = self.receive()
            except SocketClosed as closed:
                raise StepFailed(f"{closed}, after {seen}") from None
            if message is None:
                raise StepFailed(
                    f"Expected {list(wanted)} within {LIVE_TIMEOUT} s each, got {seen}"
                )
            seen.append(message)
            if message in missing:
                missing.remove(message)


def expect(response: Response, status: int) -> Response:
    if response.status != status:
        message = f"Expected status {status}, got {response.status}"
        if response.header("Location").startswith("https:") and response.url.startswith("http:"):
            message += " to HTTPS. Without a TLS proxy in front, pass --forwarded-proto https"
        raise StepFailed(message, response)
    return response


def check(condition: bool, message: str, response: Response | None = None) -> None:
    if not condition:
        raise StepFailed(message, response)


def api_json(response: Response, status: int = 200) -> Any:
    return expect(response, status).json()


@dataclass
class Player:
    name: str
    client: Client
    id: int | None = None

    def api(self, method: str, path: str, body: Any = None, status: int = 200) -> Any:
        return api_json(self.client.request(method, f"/api/v1{path}", body), status)


class Smoke:
    def __init__(self, args: argparse.Namespace):
        self.args = args
        self.base = args.base_url.rstrip("/")
        suffix = secrets.token_hex(4)
        # Random, with the capital letter and digit the validators ask for, and
        # long enough (37+ characters) that it can never be "too similar" to the
        # 16-character username: SequenceMatcher's ratio stays at most 32/53
        self.password = f"{secrets.token_urlsafe(24)}-P4ss"
        self.a = Player(f"smoke-{suffix}-a", self.client())
        self.b = Player(f"smoke-{suffix}-b", self.client())
        # B's live-updates socket; None while live updates are off on the server
        self.live: LiveSocket | None = None
        # Closes the sockets at the end
        self.sockets = contextlib.ExitStack()

    def client(self) -> Client:
        return Client(self.base, self.args.forwarded_proto, self.args.insecure)

    def steps(self):
        steps = [
            ("the app's page", self.app_page),
            ("the app's scripts, compressed", self.app_files),
            ("other files, missing paths, old URLs", self.other_paths),
            ("register two players", self.register),
            ("the CSRF check", self.csrf_check),
            ("a live-updates socket, and another site's refused", self.live_open),
            ("find a 1v1 queue", self.find_queue),
            ("search until the matchmaker matches them", self.search),
            ("the matchmaker's live update", self.live_match_found),
            ("the match room", self.match_room),
            ("report and confirm the result", self.play),
            ("the match's live updates", self.live_match_changed),
            ("stats, leaderboard and rating history", self.stats),
            ("the admin", self.admin),
            ("log out", self.log_out),
            ("logging out closes the live-updates socket", self.live_log_out),
        ]
        if self.args.check_throttle:
            # Last: it leaves this address unable to log in for a minute
            steps.append(("the login limit, whatever X-Forwarded-For says", self.login_limit))
        return steps

    def run(self) -> int:
        started = time.monotonic()
        try:
            for number, (title, step) in enumerate(self.steps(), 1):
                try:
                    note = step()
                except StepFailed as failure:
                    print(f"FAIL {number:2}. {title}: {failure}", file=sys.stderr)
                    if failure.response is not None:
                        print(failure.response.describe(), file=sys.stderr)
                    return 1
                print(f"ok   {number:2}. {title}" + (f": {note}" if note else ""), flush=True)
        finally:
            self.sockets.close()
        print(f"Smoke test passed in {time.monotonic() - started:.1f} s")
        return 0

    # 1
    def app_page(self) -> str:
        client = self.client()
        for path in ["/", "/play"]:
            response = expect(client.get(path), 200)
            check(
                response.header("Content-Type").startswith("text/html"),
                "Expected the app's HTML page",
                response,
            )
            check(response.header("Cache-Control") == "no-cache", "Expected no-cache", response)
            scripts = re.findall(r"/_app/immutable/[^\"'\s]+\.js", response.text)
            check(bool(scripts), "The page references no /_app/immutable/ script", response)
        self.script = scripts[0]
        return "/ and /play"

    # 2
    def app_files(self) -> str:
        response = expect(
            self.client().get(self.script, headers={"Accept-Encoding": "br, gzip"}), 200
        )
        check("immutable" in response.header("Cache-Control"), "Expected immutable", response)
        check(
            response.header("Content-Encoding") == "br",
            "Expected the brotli copy (the build's precompress option)",
            response,
        )
        return self.script

    # 3
    def other_paths(self) -> None:
        client = self.client()
        response = expect(client.get("/_app/version.json"), 200)
        check(response.header("Cache-Control") == "no-cache", "Expected no-cache", response)
        expect(client.get("/static/admin/css/base.css"), 200)
        expect(client.get("/_app/immutable/missing.js"), 404)
        response = expect(client.get("/api/v1/nope"), 404)
        check("/_app/" not in response.text, "Expected a 404, not the app's page", response)
        response = expect(client.get("/matchmaking/match/7/"), 301)
        check(response.header("Location") == "/matches/7", "Expected /matches/7", response)

    # 4
    def register(self) -> str:
        for player in (self.a, self.b):
            token = player.api("GET", "/auth/csrf")["csrf_token"]
            check(bool(token), "Expected a CSRF token")
            user = player.api(
                "POST",
                "/auth/register",
                {"username": player.name, "password": self.password},
                status=201,
            )
            check(user["username"] == player.name, f"Expected {player.name}, got {user}")
            player.id = user["id"]
            me = player.api("GET", "/me")
            check(me["id"] == player.id, f"/me says {me}, expected id {player.id}")
        return f"{self.a.name}, {self.b.name}"

    # 5
    def csrf_check(self) -> None:
        visitor = self.client()
        api_json(visitor.get("/api/v1/auth/csrf"))
        body = {"username": self.a.name, "password": self.password}
        response = visitor.post("/api/v1/auth/login", body, csrf=False)
        error = api_json(response, 403)
        check(error["code"] == "csrf_failed", "Expected csrf_failed", response)

    # 6
    def live_open(self) -> str:
        try:
            with self.b.client.live(origin="https://evil.example"):
                pass
        except InvalidStatus as error:
            check(
                error.response.status_code == 403,
                f"Expected 403 for another site's page, got {error.response.status_code}",
            )
        else:
            raise StepFailed("A socket from https://evil.example was accepted")

        try:
            live = LiveSocket(self.sockets.enter_context(self.b.client.live()))
        except InvalidStatus as error:
            raise StepFailed(f"The handshake was refused: {error.response.status_code}") from None
        try:
            hello = live.receive()
        except SocketClosed as closed:
            if closed.code != PUSH_DISABLED:
                raise StepFailed(str(closed)) from None
            if self.args.require_push:
                raise StepFailed(
                    "Live updates are off on this server (4503). Is REDIS_URL set?"
                ) from None
            return "push disabled, skipped"
        self.live = live
        check(hello is not None, f"No hello within {LIVE_TIMEOUT} s")
        check(
            hello["type"] == "hello" and hello["protocol"] == 1 and hello["user_id"] == self.b.id,
            f"Expected a hello for user {self.b.id}, got {hello}",
        )
        return f"hello for {self.b.name}"

    # 7
    def find_queue(self) -> str:
        games = self.a.api("GET", "/games")
        for game in games:
            for queue in game["queues"]:
                if queue["team_sizes"] == [1, 1]:
                    self.game, self.queue = game, queue
                    return f"{game['name']} {queue['name']}"
        raise StepFailed(f"No queue with team_sizes [1, 1] in {games} (run seed_demo)")

    # 8
    def search(self) -> str:
        try:
            for player in (self.a, self.b):
                status = player.api("PUT", "/matchmaking/ticket", {"queue_id": self.queue["id"]})
                check(status["status"] == "searching", f"{player.name} isn't searching: {status}")
            return self.wait_for_match()
        except StepFailed:
            # Stop searching, so the next run's players aren't matched with these
            for player in (self.a, self.b):
                with contextlib.suppress(StepFailed):
                    player.client.request("DELETE", "/api/v1/matchmaking/ticket")
            raise

    def wait_for_match(self) -> str:
        deadline = time.monotonic() + self.args.timeout
        while True:
            statuses = [player.api("POST", "/matchmaking/heartbeat") for player in (self.a, self.b)]
            matches = {status["current_match_id"] for status in statuses}
            if all(status["status"] == "match_found" for status in statuses):
                check(len(matches) == 1, f"The players are in different matches: {statuses}")
                self.match_id = matches.pop()
                return f"match {self.match_id}"
            if time.monotonic() > deadline:
                raise StepFailed(
                    f"No match within {self.args.timeout:g} s: {statuses}. "
                    "Is `manage.py run_matchmaker` running?"
                )
            time.sleep(HEARTBEAT_INTERVAL)

    # 9
    def live_match_found(self) -> str:
        if self.live is None:
            return "skipped"
        # One for B's own search, one from the matchmaker's process
        try:
            self.live.expect({"type": "matchmaking.changed"}, {"type": "matchmaking.changed"})
        except StepFailed as failure:
            raise StepFailed(
                f"{failure}. The second comes from the matchmaker: does it reach Redis?"
            ) from None
        return "from the app server and from the matchmaker"

    # 10
    def match_room(self) -> None:
        rooms = [player.api("GET", "/matches/current") for player in (self.a, self.b)]
        for player, room in zip((self.a, self.b), rooms, strict=True):
            check(room["id"] == self.match_id, f"{player.name}'s current match is {room['id']}")
            check(len(room["teams"]) == 2, f"Expected two teams: {room}")
            check(room["status"] == "awaiting_scores", f"Expected awaiting_scores: {room}")
            [mine] = [team for team in room["teams"] if team["index"] == room["my_team_index"]]
            check(
                [p["user"]["id"] for p in mine["players"]] == [player.id],
                f"{player.name} isn't alone on their team: {room}",
            )
        check(
            rooms[0]["my_team_index"] != rooms[1]["my_team_index"],
            f"Both players are on one team: {rooms}",
        )
        self.room = rooms[0]

    # 11
    def play(self) -> str:
        path = f"/matches/{self.match_id}"
        mine = self.room["my_team_index"]
        scores = [
            {"team_index": team["index"], "score": 6 if team["index"] == mine else 3}
            for team in self.room["teams"]
        ]
        room = self.a.api("POST", f"{path}/scores", {"scores": scores})
        check(room["status"] == "awaiting_confirmation", f"Expected awaiting_confirmation: {room}")

        room = self.b.api("GET", path)
        check(room["needs_my_confirmation"] is True, f"B isn't asked to confirm: {room}")
        seen = [{"team_index": team["index"], "score": team["score"]} for team in room["teams"]]
        room = self.b.api("POST", f"{path}/scores/confirm", {"scores": seen})
        check(room["status"] == "concluded", f"Expected concluded: {room}")

        deltas = {
            player["user"]["id"]: player["rating_delta"]
            for team in room["teams"]
            for player in team["players"]
        }
        check(None not in deltas.values(), f"Expected both rating changes: {room}")
        check(deltas[self.a.id] > 0, f"The winner's rating went down: {room}")
        return f"{self.a.name} {deltas[self.a.id]:+}, {self.b.name} {deltas[self.b.id]:+}"

    # 12
    def live_match_changed(self) -> str:
        if self.live is None:
            return "skipped"
        # A's report and B's confirmation; then the concluded match moves B's
        # current match on
        changed = {"type": "match.changed", "match_id": self.match_id}
        self.live.expect(changed, changed, {"type": "matchmaking.changed"})
        return f"match {self.match_id}"

    # 13
    def stats(self) -> None:
        game_id = self.game["id"]
        stats = self.a.api("GET", "/me/stats")
        check(stats["matches_played"] == 1, f"Expected one match played: {stats}")
        for player in (self.a, self.b):
            board = player.api("GET", f"/games/{game_id}/leaderboard")
            me = board["me"]
            check(
                me is not None and me["user"]["id"] == player.id,
                f"{player.name} isn't on the leaderboard: {board}",
            )
        history = self.a.api("GET", f"/me/games/{game_id}/rating-history")
        check(len(history["points"]) == 1, f"Expected one rating point: {history}")
        [game] = [game for game in self.a.api("GET", "/games") if game["id"] == game_id]
        check(game["my_rating"] is not None, f"Expected a rating: {game}")

    # 14
    def admin(self) -> None:
        expect(self.client().get("/admin/login/"), 200)

    # 15
    def log_out(self) -> None:
        expect(self.a.client.post("/api/v1/auth/logout"), 204)
        expect(self.a.client.get("/api/v1/me"), 401)

    # 16
    def live_log_out(self) -> str:
        if self.live is None:
            return "skipped"
        expect(self.b.client.post("/api/v1/auth/logout"), 204)
        try:
            message = self.live.receive()
        except SocketClosed as closed:
            check(closed.code == UNAUTHORIZED, f"Expected 4401, got {closed.code}")
            return "4401"
        raise StepFailed(f"Expected the socket to close with 4401, got {message}")

    # 17, with --check-throttle
    def login_limit(self) -> str:
        limit = self.args.check_throttle
        client = self.client()
        api_json(client.get("/api/v1/auth/csrf"))
        attempts = itertools.count(1)

        def failed_login() -> Response:
            # A different made-up address each time: a client choosing its own
            # address must not get round the limit
            attempt = next(attempts)
            body = {"username": self.a.name, "password": f"wrong-{self.password}"}
            forged = f"198.51.100.{attempt % 256}"
            response = client.post("/api/v1/auth/login", body, headers={"X-Forwarded-For": forged})
            if response.status != 429:
                error = api_json(response, 400)
                check(
                    error["code"] == "invalid_credentials", "Expected invalid_credentials", response
                )
            return response

        # Use up the current window. Windows are fixed, so it may already be
        # partly used, or turn during these requests: then up to twice the limit pass
        for _ in range(2 * limit + 1):
            if (throttled := failed_login()).status == 429:
                break
        else:
            raise StepFailed(
                f"No 429 after {2 * limit + 1} failed logins. Is the login limit {limit}/minute "
                "(OPENLADDER_THROTTLE_LOGIN), and is a proxy in front of the app server?"
            )
        self.check_throttled(throttled)

        # A whole window: exactly `limit` logins, then 429
        wait = int(throttled.header("Retry-After"))
        check(wait <= 60, f"Expected a per-minute limit, got Retry-After: {wait}", throttled)
        time.sleep(wait + 0.5)
        for number in range(1, limit + 1):
            response = failed_login()
            check(
                response.status != 429,
                f"429 after {number - 1} logins in a new window, expected {limit}",
                response,
            )
        self.check_throttled(failed_login())
        return f"{limit} failed logins a minute, then 429"

    def check_throttled(self, response: Response) -> None:
        error = api_json(response, 429)
        check(error["code"] == "too_many_requests", "Expected too_many_requests", response)
        check(response.header("Retry-After").isdigit(), "Expected Retry-After seconds", response)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0].strip())
    parser.add_argument("base_url", help="the site's address, e.g. http://127.0.0.1:8000")
    parser.add_argument(
        "--forwarded-proto",
        choices=["http", "https"],
        help="send X-Forwarded-Proto, as a TLS proxy does",
    )
    parser.add_argument(
        "--insecure", action="store_true", help="accept a certificate the system doesn't trust"
    )
    parser.add_argument(
        "--timeout",
        type=float,
        default=60,
        help="seconds to wait for the matchmaker to match the players (default: 60)",
    )
    parser.add_argument(
        "--require-push",
        action="store_true",
        help="fail if live updates are off on the server (no Redis), instead of skipping them",
    )
    parser.add_argument(
        "--check-throttle",
        type=int,
        metavar="N",
        help="check that the login limit, N a minute per address, ignores X-Forwarded-For",
    )
    args = parser.parse_args()
    if args.check_throttle is not None and args.check_throttle < 1:
        parser.error("--check-throttle needs a limit of at least 1")
    return Smoke(args).run()


if __name__ == "__main__":
    sys.exit(main())
