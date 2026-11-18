# Live updates

How the app hears about changes as they happen: "match found", a queue
status that changed in another tab, an opponent's reported score. Each tab
holds one WebSocket to the server, which tells it what to fetch again.

Live updates only speed things up. Every page also polls (a 30-second safety
net while the socket is open, and its normal pace while it isn't), so a site
without them, or a lost message, only shows changes later. Nothing is ever
wrong because of them.

## How it works

```
browser tab ──HTTPS── /api/v1/* ──────► app server (uvicorn) ─┐ writes, then after the commit
     │                                                        │ publishes to "user.<id>"
     └──WSS── /ws/v1/live ──► origin check ──► session ──► LiveConsumer ◄──────┐
                                                                               │
          manage.py run_matchmaker (its own process) ── writes, then publishes ──► Redis
```

- **Notify, then fetch.** A message says only what may have changed, such as
  "match 7". The app then fetches it through the API like any poll, so the
  API stays the only description of the data, and nothing on the socket
  depends on who is looking.
- **One group per user.** Each socket joins its user's group, `user.<id>`. A
  change to a match goes to each of its players' groups; a change to
  someone's queue status goes to theirs. The app never chooses what it
  subscribes to, so there is nothing to authorise per message.
- **Redis carries them** between processes ([Django
  Channels](https://channels.readthedocs.io/)' Redis channel layer). The
  matchmaker runs in a process of its own, so without Redis its "match found"
  could never reach a socket. Without `REDIS_URL`, live updates are off: the
  socket closes with 4503 and the app polls, as it does on a server that has
  them while the socket is down.
- **Delivery is at most once.** A message published while a socket is
  reconnecting, or dropped by Redis, is lost; the app fetches everything
  again whenever a socket opens, and the safety net catches the rest.

## The protocol, version 1

The app connects to `wss://<site>/ws/v1/live` (`ws://` over plain HTTP), from
a page of the same site, with its session cookie. The messages are JSON
objects; `matchmaking/live/events.py` defines them, and the app's types are
generated from it (they are in `openapi.json`, like the API's).

| From | `type` | Fields | When |
|---|---|---|---|
| server | `hello` | `protocol` (1), `user_id`, `ping_interval` (seconds), `keepalive` (always false for now) | once the socket receives its user's messages |
| server | `ping` | | every `ping_interval` seconds |
| server | `matchmaking.changed` | | `GET /api/v1/matchmaking/status` may answer something new |
| server | `match.changed` | `match_id` | `GET /api/v1/matches/{match_id}` may answer something new |
| app | `pong` | | in answer to each `ping` |

The app answers every ping, and treats a socket that has been silent for 2.5
ping intervals as dead (after a laptop slept, say): it closes it and
reconnects. The server ignores what the app sends, `pong` included, for now.

| Close code | Meaning | What the app does |
|---|---|---|
| 1001, 1006, 1011, 1012 | the server is restarting, the network failed, a server error | reconnects after a random wait of up to 1 s, 2 s, 4 s, … 30 s |
| 4000 | the socket reached its maximum age (about an hour) | reconnects at once, which checks the session again |
| 4400 | this protocol version isn't served any more | stays off, and looks for a new version of the app |
| 4401 | not signed in, or the session ended | stays off until someone signs in again |
| 4404 | no such path | stays off |
| 4503 | live updates are off on this server | stays off, and polls |

A handshake from another site's page gets HTTP 403 (the browser reports 1006).

**Changing the protocol.** A new message type or a new field stays in
version 1: the app ignores what it doesn't know, and so does the server.
Anything else needs a new path, `/ws/v2/live`, served next to the old one for
a release, after which the old one closes with 4400.

## Security

- **Same origin only.** A browser sends a site's cookies with a WebSocket
  handshake whichever page opens it, so the server applies the rule of
  Django's CSRF check: the `Host` must be allowed (`ALLOWED_HOSTS`), and the
  `Origin` must be this site (`https://` for a `wss://` socket) or listed in
  `DJANGO_CSRF_TRUSTED_ORIGINS`.
- **The session is checked when the socket opens,** without changing it.
  (Channels' own check signs a user out of the whole site when their session
  was signed with an old secret key during a [key
  rotation](deployment.md#rotating-the-secret-key).)
- **Afterwards,** logging out closes the sockets of that session at once, and
  every socket closes after its maximum age, so a session that expired or a
  user who was deactivated loses it within about an hour. Meanwhile it only
  ever says "this may have changed": every fetch it causes is checked on its
  own.

## Publishing

`matchmaking.live` publishes after the current transaction commits, so a tab
that fetches on a message sees the change, and a change that is rolled back
(a 409, an error) publishes nothing. Publishing never fails a request or a
matchmaker tick: a Redis that is down or slow costs a request a second at
most, and a warning in the log.

**The rule:** every change to what `GET /api/v1/matchmaking/status` or
`GET /api/v1/matches/{match_id}` answers calls `notify_matchmaking()` or
`notify_match()` after its writes, in the same transaction. These do today:

| Change | Tells |
|---|---|
| starting, switching, resuming or stopping a search (`api/queueing.py`) | the searcher (their other tabs and devices) |
| renaming a team, reporting, confirming or rejecting a result (`scoring.py`) | the match's players |
| the last confirmation, which concludes the match | the players, about their queue status too |
| a new match (`matchmaker.match_queue()`) | its players: "match found" |
| a search abandoned for 24 hours, deleted by the matchmaker | its player |

A heartbeat, a search pausing (nothing writes anything), the admin,
`seed_demo` and `recompute_ratings` publish nothing; open pages catch up
within the 30-second safety net. A forgotten call is the same: a change that
shows up late, never a wrong page.

## Running it

**In development**, `uv run honcho -f Procfile.dev start` serves WebSockets
too (with uvicorn), and Vite forwards `/ws` to it. Without Redis, which is
the default, the socket closes with 4503 and the app polls: nothing else is
needed. To work on live updates, start Redis with
`docker compose -f compose.dev.yaml up -d redis` (or a local `redis-server`),
set `REDIS_URL=redis://127.0.0.1:6379/0` in `.env` and restart honcho. The
tests never use that Redis, whatever `.env` says: they run without live
updates, and turn on an in-memory channel layer where they need them.

**In production**, the [Docker Compose setup](deployment.md#docker-compose)
runs Redis and needs nothing more. Without Docker, set `REDIS_URL`, run the
app server with uvicorn, and make sure the proxy passes WebSockets on:
[Caddy](deployment.md#the-reverse-proxy) does by itself, nginx needs the
lines in [Your own reverse proxy](deployment.md#your-own-reverse-proxy).

**Settings:** `LIVE_PING_INTERVAL` (25 seconds) and `LIVE_MAX_AGE` (3600
seconds, plus up to 5 minutes at random, so that the sockets opened together
after a restart don't all reconnect together again) in
`openladder/settings.py`.

**Checking it:** in the browser's developer tools, the Network tab's WS
filter shows the socket to `/ws/v1/live` and its messages. The smoke test
(`scripts/smoke.py`) follows a match over it; `--require-push` makes "live
updates are off" a failure instead of a skipped step.

## When things go wrong

| What | What happens | The app catches up |
|---|---|---|
| Redis is down | publishing logs a warning; open sockets close (1011) and reconnect with growing waits; the rate limits are off too ([deployment](deployment.md#troubleshooting)) | by polling, and at once when Redis is back |
| A deploy or a restart | sockets close (1012 or 1006) and reconnect within seconds | it fetches everything again when the socket opens |
| A laptop sleeps, Wi-Fi changes | the socket only looks open | the watchdog, or the check when the page wakes up, reconnects |
| A phone locks | the page stops, and a search pauses after 30 seconds, as without live updates | on unlocking: it reconnects, fetches, and shows the paused search |
| A message is lost | nothing visible | the 30-second safety net |
