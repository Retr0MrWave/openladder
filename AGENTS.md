# Agent instructions

Guidance for AI coding agents working in this repository. Humans should read
[README.md](README.md) and [CONTRIBUTING.md](CONTRIBUTING.md); everything in
CONTRIBUTING.md applies to agents too.

## Project

OpenLadder adds matchmaking and skill ratings to multiplayer games that don't
have their own: a SvelteKit single-page app backed by a Django Ninja JSON
API. [docs/ratings.md](docs/ratings.md) explains the rating model, fairness
and the replay command, including legal limits on what the rating code may
do. [docs/deployment.md](docs/deployment.md) explains how production runs it.

- `openladder/`: Django project (settings, root URLs, WSGI/ASGI)
  - `spa.py`: serves the app's build. WhiteNoise serves its files; this
    catch-all, the last URL pattern, answers every app route with its
    `200.html`, except under the reserved prefixes (`api`, `admin`,
    `static`, ...)
  - `checks.py`: deploy checks for the build and `collectstatic`
- `matchmaking/`: the main app
  - `models.py`: games, queues, tickets (players queueing), matches,
    scores, ratings, format handicaps
  - `matchmaker.py`: matchmaking ticks (fairness, team forming) and rating
    updates with openskill; the model's options are set once, on `MODEL`
  - `ratings.py`: the only place that turns `mu`/`sigma` into displayed
    ratings and deltas, rating order and the provisional rule
  - `scoring.py`: the rules for reporting, confirming and rejecting a
    match's result
  - `live/`: live updates ([docs/live-updates.md](docs/live-updates.md)):
    the `/ws/v1/live` WebSocket (Django Channels, Redis between processes),
    its typed messages (`events.py`, exported into the API schema) and
    `notify_matchmaking()` / `notify_match()`, which publish after commit
  - `api/`: the Django Ninja API under `/api/v1/`, one router per area.
    Shared modules:
    - `security.py`: `session_auth` (the default) and `csrf_auth` (login,
      register, logout); `auth=None` only on GET endpoints
    - `errors.py`: the error format, `ErrorCode` and `error_responses()`
    - `schemas.py` / `common.py`: shared schemas and helpers
    - `testing.py`: test helpers (users, queues, matches, CSRF clients)
    - `throttling.py`: the per-address rate limits on logging in (the admin's
      login form too) and registering
  - `urls.py`: only redirects, from the old pages' addresses to the app's
  - `management/commands/`: `run_matchmaker` (the matchmaker's own process),
    `seed_demo`, `recompute_ratings` (replays the match history)
- `frontend/`: the SvelteKit SPA (TypeScript, Tailwind), built with
  `adapter-static` into `frontend/build/`, which Django serves. Config is in
  `vite.config.ts`; there is no `svelte.config.js` since SvelteKit 3
- `scripts/smoke.py`: plays a match through `/api/v1` against a running web
  server and matchmaker, and follows it over the live-updates socket (CI's
  `smoke` and `compose` jobs); its one dependency is in its inline metadata
- `Dockerfile`, `compose.yaml`, `deploy/`: the production image and Docker
  Compose stack ([docs/deployment.md](docs/deployment.md));
  `openladder/test_deploy_files.py` checks their safety rules without Docker.
  `compose.dev.yaml` runs PostgreSQL and Redis for development

In `frontend/src/`, `routes/(public)/` holds the sign-in pages and
`routes/(app)/` every page behind the auth guard, inside the shell. `lib/api/`
is the generated client (`run()` in components and stores, `need()` in loads),
`lib/ui/` the generic components, `lib/shell/` and `lib/home/` the shell and
Home, `lib/stores/` the session and the live queue status, `lib/live/` polling
and push, `lib/nav.ts` the typed links and `lib/testing/` the spec helpers.
Each page area has its own folder (`lib/auth/`, `lib/play/`, `lib/match/`,
`lib/stats/`). Rules for pages:

- Change shared files (the folders above, `vite.config.ts`, `app.html`,
  `layout.css`) only in a PR about them. Define a new shared piece locally,
  with a unique name, and promote it in a follow-up.
- No `fetch` outside `lib/api/`, no polling, refresh or retry timers outside
  `lib/live/` and the live stores, no `{@html}` and no `localStorage`.
- Link and navigate with `href.*()` from `lib/nav.ts` or `resolve()`.
- Start loops from `onMount`, never from `$effect`. Components in `(app)` read
  the user from `data.user`, never `session.user`.
- Never put native `disabled` on a control that may have focus
  (`aria-disabled` instead), move focus on purpose when an action swaps a
  control out, and give forms with custom validation `novalidate`.
- Stay within the browser baseline (Safari and iOS 16.4, Chrome 111,
  Firefox 128): no `AbortSignal.any()` and no `popover`.
- Every page renders `<PageTitle>`. Specs that call the API or import `$app/*`
  are named `*.svelte.spec.ts`: only the browser project can run them.
- The "Source code" link comes from `VITE_SOURCE_URL` at build time; a fork
  that serves users must point it at its own source (AGPL section 13).

## Commands

Always run Python through uv:

```sh
cp .env.example .env                          # once, for local settings
uv run manage.py migrate
uv run manage.py seed_demo
uv run honcho -f Procfile.dev start           # dev server (uvicorn) + matchmaker
uv run pytest                                 # tests
uv run pytest --cov --cov-report=term-missing # tests with a coverage report, as in CI
uv run ruff check . && uv run ruff format .   # lint + format
uv run manage.py makemigrations --check --dry-run
uv run scripts/smoke.py http://127.0.0.1:8000 # a whole match against honcho, after `pnpm build`
uv add <pkg>  /  uv add --dev <pkg>           # dependencies (never pip)
docker compose -f compose.dev.yaml up -d      # optional: PostgreSQL and Redis on 127.0.0.1 (.env.example)
```

Run the frontend's commands in `frontend/` with pnpm (Node 24+):

```sh
pnpm install
pnpm exec playwright install --only-shell chromium  # once, for component tests
pnpm dev                                            # :5173, proxies /api and /ws to Django on :8000
pnpm lint && pnpm check && pnpm test && pnpm build
pnpm format
pnpm add -D <pkg>                                   # dependencies (never npm or yarn)
```

After changing anything in `matchmaking/api/`, run `pnpm --dir frontend api:gen`
and commit `frontend/src/lib/api/generated/`. The same applies to dependency PRs
that bump `django-ninja`, `pydantic`, `openapi-typescript` or `openapi-fetch`
(Dependabot's `api-schema` and `api-client` groups): when CI's drift check fails
on one, check out its branch, run `pnpm --dir frontend api:gen`, review the diff
and push the result to the PR. Never edit those files by hand, not even to
resolve a merge conflict: rebase and regenerate them.

## Rules

- Work on one branch and pull request per issue; never push to `main`
  directly. A small fix (a typo, wording, styling, a bug fix in one or two
  files) may skip the issue if its PR says what was wrong. PRs are
  squash-merged, so make the PR title a commit-style subject.
- Keep changes focused; match the surrounding code's style.
- Don't add entries to `[tool.ruff.lint.per-file-ignores]`; fix the code
  instead.
- Commit migrations together with model changes.
- Any change to what `GET /api/v1/matchmaking/status` or
  `GET /api/v1/matches/{id}` answers calls `matchmaking.live`'s
  `notify_matchmaking()` or `notify_match()` after its writes, in the same
  transaction. After changing `matchmaking/live/events.py`, run
  `pnpm --dir frontend api:gen` as for the API.
- Never commit secrets, `.env`, `db.sqlite3` or other databases.
- Don't rewrite published history or force-push to `main`.
- Keep scratch plans and notes out of the repository. Use an untracked
  directory listed in `.git/info/exclude`, not `.gitignore`.

## Attribution (mandatory)

Follow [AI-assisted contributions](CONTRIBUTING.md#ai-assisted-contributions):

- **Commits:** end every commit message you write with a `Co-authored-by:`
  trailer naming your model, for example
  `Co-authored-by: Claude Opus 5.5 <noreply@anthropic.com>`.
- **Pull requests and issues:** add the `ai-generated` label and end the
  description with a line naming the tool, for example
  `🤖 Generated with [Claude Code](https://claude.com/claude-code)`.
- **Never** include links to chat logs or session transcripts.
