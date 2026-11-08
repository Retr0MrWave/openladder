# OpenLadder

Open-source matchmaking and skill ratings for real-world games and sports.

Players queue for a game, OpenLadder groups them into balanced teams by
rating, and after the match the players report and confirm the score. Ratings
update automatically and feed per-game leaderboards and rating history graphs.
[docs/ratings.md](docs/ratings.md) explains how ratings work.

> [!NOTE]
> OpenLadder is being modernised: the frontend is moving to SvelteKit and the
> backend to a typed JSON API. Expect breaking changes until the first release.

## Features

- Games with any number of queues, each with its own team format (`1,1` for
  1v1, `2,2` for 2v2, `1,1,1` for a three-way free-for-all, and so on)
- Matchmaking that balances teams by rating, waiting longer for a fairer match
  before settling for a worse one
- Match rooms where teams can rename themselves and report scores, which the
  other players then confirm
- Per-game ratings, leaderboards and rating history, with a learned handicap
  for uneven formats such as 1v2, and games where the lowest score wins
- Django admin for managing games, queues, matches and users

## Getting started

You need [uv](https://docs.astral.sh/uv/getting-started/installation/). It
installs the right Python version and all dependencies for you.

```sh
git clone https://github.com/Retr0MrWave/openladder.git
cd openladder
cp .env.example .env                 # local development settings
uv run manage.py migrate             # create the SQLite database
uv run manage.py seed_demo           # add some demo games and queues
uv run manage.py createsuperuser     # create an admin account
uv run honcho -f Procfile.dev start  # start the web server and the matchmaker
```

Then open <http://127.0.0.1:8000>. Press Ctrl+C to stop both.

[honcho](https://honcho.readthedocs.io/) runs the two processes listed in
[`Procfile.dev`](Procfile.dev): Django's development server and the matchmaker.
With the web server alone you can browse the site, but no matches will be
made.

### Playing a test match

A match needs at least as many players as the queue's format, so you need
several accounts logged in at once. The easiest way is a normal window plus a
private window (or a second browser):

1. Register a different account in each window.
2. In both, go to **Matchmaking**, start queueing and pick **Tennis →
   Singles** (a 1v1 queue).
3. When a match is found, both players go to the match room.
4. One player submits the score, and everyone else confirms it. Ratings update
   once all players have confirmed.

The other demo queues need more players: Doubles needs 4, and the TestGame
queues need 3.

### Admin panel

The admin panel lives at <http://127.0.0.1:8000/admin/> and isn't linked from
the site. Log in with the superuser you created to add or edit games, queues
and matches, or to give other users staff access.

A queue's **match format** is a comma-separated list of team sizes, for
example `1,1` for 1v1 or `2,2` for 2v2. It needs at least two teams, each of
at least one player. Turn on a game's **lower score wins** for games like
golf.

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

### New frontend

The SvelteKit app that will replace the current pages lives in `frontend/`.
It needs [Node.js](https://nodejs.org/) 24 or later and
[pnpm](https://pnpm.io/installation):

```sh
cd frontend
pnpm install
pnpm exec playwright install --only-shell chromium  # browser for the component tests
pnpm dev                                            # http://localhost:5173
```

The dev server forwards `/api`, `/admin` and `/static` to Django on port 8000,
so keep honcho running alongside it. Until the app has its own
login page, log in on the Django site at <http://localhost:8000>. Browsers
share cookies between ports on the same host name, so the session carries over
to the dev server.

## Development

```sh
uv run pre-commit install  # lint and format on every commit
uv run pytest              # run the tests
uv run ruff check .        # lint
uv run ruff format .       # format
```

In `frontend/`:

```sh
pnpm lint    # Prettier and ESLint
pnpm format  # format with Prettier
pnpm check   # type-check
pnpm test    # Vitest; component tests run in headless Chromium
pnpm build   # static build in frontend/build/
```

After changing anything in `matchmaking/api/`, run
`pnpm --dir frontend api:gen` and commit `frontend/src/lib/api/generated/`.

Configuration is read from environment variables or a `.env` file; see
[`.env.example`](.env.example) for the options.

Work is tracked on the project's GitHub Project board. See
[CONTRIBUTING.md](CONTRIBUTING.md) before opening a pull request. It includes
the project's rules for crediting AI-assisted work.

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
