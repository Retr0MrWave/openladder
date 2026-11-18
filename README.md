# OpenLadder

Open-source matchmaking and skill ratings for multiplayer games that don't
have their own.

Many multiplayer games, older ones especially, only offer server browsers or
private lobbies. OpenLadder adds the missing matchmaking: players queue on its
website, it groups them into balanced teams by rating, they play the match in
the game itself, and afterwards they report and confirm the score. Ratings
update automatically and feed per-game leaderboards and rating history graphs.
[docs/ratings.md](docs/ratings.md) explains how ratings work.

> [!NOTE]
> OpenLadder hasn't had its first release yet. Expect breaking changes until
> then.

## Features

- Games with any number of queues, each with its own team format (`1,1` for
  1v1, `2,2` for 2v2, `1,1,1` for a three-way free-for-all, and so on)
- Matchmaking that balances teams by rating, waiting longer for a fairer match
  before settling for a worse one
- Match rooms where teams can rename themselves and report scores, which the
  other players then confirm
- Per-game ratings, leaderboards and rating history, with a learned handicap
  for uneven formats such as 1v2, and games where the lowest score wins
- Live updates: "match found" and the other players' scores show up at once,
  even in a background tab
- Django admin for managing games, queues, matches and users

## Getting started

You need [uv](https://docs.astral.sh/uv/getting-started/installation/), which
installs the right Python version and all Python dependencies for you, and
for the app itself [Node.js](https://nodejs.org/) 24 or later and
[pnpm](https://pnpm.io/installation).

```sh
git clone https://github.com/Retr0MrWave/openladder.git
cd openladder
cp .env.example .env                 # local development settings
uv run manage.py migrate             # create the SQLite database
uv run manage.py seed_demo           # add some demo games and queues
uv run manage.py createsuperuser     # create an admin account
pnpm --dir frontend install          # the app's dependencies
uv run honcho -f Procfile.dev start  # start the web server and the matchmaker
```

[honcho](https://honcho.readthedocs.io/) runs the two processes listed in
[`Procfile.dev`](Procfile.dev): the web server, uvicorn, which serves the API,
the admin and the live updates and reloads when the code changes, and the
matchmaker. With the web server alone you can browse the site, but no matches
will be made.

The app is a SvelteKit single-page app in `frontend/`. In a second terminal,
start its development server:

```sh
pnpm --dir frontend dev  # http://localhost:5173
```

Then open <http://localhost:5173>. It reloads as you edit the app, and
forwards `/api`, `/admin`, `/static` and `/ws` to Django on port 8000. Press
Ctrl+C in each terminal to stop.

Django serves the app at <http://127.0.0.1:8000> as well, from its last build
(`pnpm --dir frontend build`), the way a production server does. Without a
build, its pages say how to make one.

### Live updates (optional)

Pages hear about changes, such as "match found", over a WebSocket, and Redis
carries them from the matchmaker's process to it. Without Redis, the default,
pages poll instead and show changes a few seconds later; nothing else
changes. To work with live updates, start Redis with
`docker compose -f compose.dev.yaml up -d redis` (or run a local
`redis-server`), set `REDIS_URL=redis://127.0.0.1:6379/0` in `.env` and
restart honcho. [docs/live-updates.md](docs/live-updates.md) explains how
they work.

### Playing a test match

A match needs at least as many players as the queue's format, so you need
several accounts signed in at once. The easiest way is a normal window plus a
private window (or a second browser):

1. Create a different account in each window (**Create one** on the sign-in
   page).
2. In both, go to **Play**, pick **Tennis** and choose **Find match** on
   **Singles** (a 1v1 queue).
3. When the matchmaker has matched the two of you, choose **Open match** to go
   to the match room.
4. One player reports the score, and everyone else confirms it. Ratings update
   once all players have confirmed, and **History** and **Stats** show the
   match.

The other demo queues need more players: Doubles needs 4, and the TestGame
queues need 3.

### Admin panel

The admin panel lives at <http://127.0.0.1:8000/admin/> and isn't linked from
the app. Log in with the superuser you created to add or edit games, queues
and matches, or to give other users staff access.

Players can't change or reset their own password yet
([#48](https://github.com/Retr0MrWave/openladder/issues/48)). Until they can,
staff reset it for them: open the user under **Users** in the admin and choose
**Reset password**, or run `uv run manage.py changepassword USERNAME`.

A queue's **match format** is a comma-separated list of team sizes, for
example `1,1` for 1v1 or `2,2` for 2v2. It needs at least two teams, each of
at least one player. Turn on a game's **lower score wins** for games where
the lowest score wins, such as races scored by finishing time.

### Running the matchmaker

The matchmaker is a process of its own, whichever web server you use. Run
exactly one:

```sh
uv run manage.py run_matchmaker               # a tick every 2 seconds
uv run manage.py run_matchmaker --interval 5  # or every 5
```

Each tick starts the matches that are ready and deletes tickets that have had
no heartbeat for 24 hours. It stops after the current tick on SIGINT or
SIGTERM. A failed tick is logged and the next one runs as usual, but after 30
failures in a row it exits with an error, so run it under something that
restarts it. `--health-file PATH` touches a file after every tick, failed or
not, for a healthcheck to watch.

### Recomputing ratings

```sh
uv run manage.py recompute_ratings --dry-run  # show what would change
uv run manage.py recompute_ratings            # or --game ID for one game
```

This resets every rating and replays the match history with the current
rating model. Stop the matchmaker first. Run it once on existing match data
after upgrading to the openskill-based ratings;
[docs/ratings.md](docs/ratings.md) has the details.

### API

The JSON API lives under `/api/v1/`. In debug mode, its interactive docs are
at <http://127.0.0.1:8000/api/v1/docs>.

### Deploying

The supported production setup is Docker Compose on one Linux server: Caddy
for TLS, the app server, the matchmaker, PostgreSQL and Redis, started with
`docker compose up -d --build`. [docs/deployment.md](docs/deployment.md)
explains how to install, configure, update and back it up, and how to run
OpenLadder without Docker.

## Development

```sh
uv run pre-commit install  # lint and format on every commit
uv run pytest              # run the tests
uv run ruff check .        # lint
uv run ruff format .       # format
```

In `frontend/`:

```sh
pnpm exec playwright install --only-shell chromium  # once: the browser for the component tests
pnpm lint    # Prettier and ESLint
pnpm format  # format with Prettier
pnpm check   # type-check
pnpm test    # Vitest; component tests run in headless Chromium
pnpm build   # static build in frontend/build/
```

After changing anything in `matchmaking/api/`, run
`pnpm --dir frontend api:gen` and commit `frontend/src/lib/api/generated/`.

Configuration is read from environment variables or a `.env` file; see
[`.env.example`](.env.example) for the options. The database is a SQLite file
unless `DATABASE_URL` says otherwise. To develop against PostgreSQL and Redis,
as production runs, `docker compose -f compose.dev.yaml up -d` starts both on
this machine, at the addresses `.env.example` gives.

Work is tracked on the project's GitHub Project board. See
[CONTRIBUTING.md](CONTRIBUTING.md) before opening a pull request. It includes
the project's rules for crediting AI-assisted work.

### Smoke test

[`scripts/smoke.py`](scripts/smoke.py) plays a whole match against a running
web server and matchmaker, through the API, as CI's `smoke` job does. It also
checks how Django serves the app's build:

```sh
pnpm --dir frontend build
uv run honcho -f Procfile.dev start            # in another terminal
uv run scripts/smoke.py http://127.0.0.1:8000
```

With Redis running (see [Live updates](#live-updates-optional)), it also
follows the match over the live-updates socket; `--require-push` makes their
absence a failure, as in CI.

Each run registers two new users (`smoke-…`), who stay in the database with
their match, so only run it against a development or staging database, never
a production one.

## History

OpenLadder started in 2023–24 as an A-level Computer Science project by Ilia
Zhuravok and Nikita Kurokhtin, under the working name `djangoPrototype2`. The
full development history from then on is kept in this repository. See
[AUTHORS.md](AUTHORS.md) for everyone who has contributed.

## License

Copyright © 2023–2026 the OpenLadder authors (see [AUTHORS.md](AUTHORS.md)).

OpenLadder is free software: you can redistribute it and/or modify it under the
terms of the GNU Affero General Public License as published by the Free
Software Foundation, either version 3 of the License, or (at your option) any
later version. See [LICENSE](LICENSE) for the full text.
