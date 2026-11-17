# Deployment

How to run OpenLadder in production on one machine, without Docker.

> [!NOTE]
> A Docker Compose setup is planned, and it will be the supported way to run a
> public site.

## What runs

- **The app server**: [uvicorn](https://www.uvicorn.org/) serving
  `openladder.asgi:application`. It answers everything: the API under
  `/api/`, the admin under `/admin/`, static files under `/static/`, and the
  SvelteKit app from `frontend/build/`. No Node.js runs on the server.
- **The matchmaker**: `manage.py run_matchmaker`. Run exactly one, next to the
  app server.
- **A reverse proxy** on the same machine, such as Caddy or nginx. It
  terminates TLS and passes every request to the app server.

The app's paths, such as `/play` or `/matches/7`, all get the app's page
(`frontend/build/200.html`), and the app's router takes over in the browser.
Paths under `/api/`, `/admin/`, `/static/`, `/_app/`, `/ws/` and `/healthz`, and
paths ending in a file extension, never get that page: if nothing answers
them, they are a plain 404.

The app's scripts and styles have content-hashed names, so browsers cache them
for good. The app's page is checked for changes on every load, so a new
version shows up as soon as the app server restarts.

## Requirements

- [uv](https://docs.astral.sh/uv/getting-started/installation/)
- [Node.js](https://nodejs.org/) 24 or later and
  [pnpm](https://pnpm.io/installation), to build the app. You can build it on
  another machine and copy `frontend/build/` over instead.
- A domain name, and a reverse proxy with a TLS certificate for it

The database is a SQLite file. That's fine for a venue or a club: the app
server and the matchmaker share it on one machine. PostgreSQL needs a driver
that OpenLadder doesn't install yet.

## Configuration

Settings come from environment variables, or from a `.env` file in the project
root. [`.env.example`](../.env.example) lists them; for production, set:

```sh
DJANGO_DEBUG=false
DJANGO_SECRET_KEY=...                       # a long random string, kept secret
DJANGO_ALLOWED_HOSTS=ladder.example.com     # the site's host name(s), comma-separated
```

Generate a secret key with
`uv run python -c "from django.core.management.utils import get_random_secret_key as k; print(k())"`.
If you start from a copy of `.env.example`, change its `DJANGO_DEBUG=true`.
Leave `DATABASE_URL` unset to use `db.sqlite3` in the project root, or point it
at another SQLite file (`sqlite:////var/lib/openladder/db.sqlite3`).

Without debug mode, HTTPS is on by default: plain HTTP requests are redirected
to HTTPS, the session and CSRF cookies are marked `Secure`, and responses carry
an HSTS header telling browsers to use only HTTPS for this host for a year.

- `DJANGO_HSTS_SECONDS` changes that year. Use something short, such as
  `3600`, until you know HTTPS works, because browsers remember the header.
  The header doesn't cover subdomains and doesn't ask for preloading; those
  are for whoever owns the domain to decide.
- `DJANGO_HTTPS=false` turns all of this off. Only use it to try a production
  build on `http://localhost`.

## Running

From a checkout of the repository:

```sh
pnpm --dir frontend install --frozen-lockfile && pnpm --dir frontend build
uv sync --locked --no-dev
uv run --no-dev manage.py collectstatic --noinput --clear   # --clear drops files whose sources were deleted
uv run --no-dev manage.py migrate
uv run --no-dev manage.py check --deploy
uv run --no-dev manage.py createsuperuser                   # the first time: an admin account
uv run --no-dev uvicorn openladder.asgi:application --host 127.0.0.1 --port 8000 --workers 2 --lifespan off
uv run --no-dev manage.py run_matchmaker                    # a second process; exactly one
```

`check --deploy` reports a missing app build (`openladder.E001`) or an empty
`static/` directory (`openladder.E002`), as well as Django's own security
warnings. Fix what it reports before you go on.

uvicorn's `--workers` sets how many processes answer requests; two suit a
small server. `--lifespan off` skips a startup step that Django doesn't use.
The matchmaker's options are in the README's
[Running the matchmaker](../README.md#running-the-matchmaker).

Players can't change or reset their own password in the app yet. Until they
can, staff reset it for them in the admin (**Users**, then **Reset password**)
or with `uv run --no-dev manage.py changepassword USERNAME`.

### Keeping it running

Run both processes under a service manager that starts them at boot and
restarts them when they exit: the matchmaker exits with an error after 30
failed ticks in a row, so that a restart gives it fresh connections. With
systemd, for example, a unit per process, with your paths and user:

```ini
# /etc/systemd/system/openladder-web.service
[Unit]
Description=OpenLadder app server
After=network.target

[Service]
User=openladder
WorkingDirectory=/srv/openladder
ExecStart=/srv/openladder/.venv/bin/uvicorn openladder.asgi:application --host 127.0.0.1 --port 8000 --workers 2 --lifespan off
Restart=always

[Install]
WantedBy=multi-user.target
```

```ini
# /etc/systemd/system/openladder-matchmaker.service
[Unit]
Description=OpenLadder matchmaker
After=network.target

[Service]
User=openladder
WorkingDirectory=/srv/openladder
ExecStart=/srv/openladder/.venv/bin/python manage.py run_matchmaker
Restart=always

[Install]
WantedBy=multi-user.target
```

Both read the settings from `/srv/openladder/.env`, and their user needs write
access to the database file and its directory. The matchmaker stops after its
current tick when systemd sends it SIGTERM.

### The reverse proxy

TLS belongs to a reverse proxy on the same machine. It must pass the `Host`
header on, set `X-Forwarded-Proto`, and **replace** `X-Forwarded-For` with the
client's address, never append to it. uvicorn trusts those headers only from
`127.0.0.1` and `::1` (the default of its `FORWARDED_ALLOW_IPS`), so with the
proxy on the same machine, Django sees that requests came over HTTPS and from
the right address.

[Caddy](https://caddyserver.com/) does all of this by default, and gets a
certificate for you:

```caddyfile
ladder.example.com {
	reverse_proxy 127.0.0.1:8000
}
```

With nginx, inside the `server` block that has your certificate:

```nginx
location / {
    proxy_pass http://127.0.0.1:8000;
    proxy_set_header Host $host;
    proxy_set_header X-Forwarded-Proto $scheme;
    # Replace, never append ($proxy_add_x_forwarded_for): a client must not choose its own address
    proxy_set_header X-Forwarded-For $remote_addr;
}
```

If pages end in a redirect loop, the proxy doesn't set `X-Forwarded-Proto`, or
it isn't on the same machine.

## Updating

```sh
# Stop the matchmaker first
git pull --ff-only
pnpm --dir frontend install --frozen-lockfile && pnpm --dir frontend build
uv sync --locked --no-dev
uv run --no-dev manage.py collectstatic --noinput --clear
uv run --no-dev manage.py migrate
# Restart the app server, then start the matchmaker
```

Back up the database before you migrate, to a directory outside the checkout:
`sqlite3 db.sqlite3 ".backup '/var/backups/openladder.sqlite3'"` copies it
safely while the app server runs. Read the release notes too: some updates need
an extra step while the matchmaker is stopped, such as
`manage.py recompute_ratings`.

A new app build takes effect only when the app server restarts: each process
reads the build when it starts, so that the page and the files it refers to
always come from the same build. Until the restart, pages loaded after the
build has started fail to load, because the build replaces the old files. To
avoid that gap, build in a second checkout and move its `frontend/build` into
place right before the restart.

## Trying a production build locally

To check a build on your own machine over plain HTTP, build the app and run
`collectstatic` and `migrate` as above, then:

```sh
DJANGO_DEBUG=false DJANGO_HTTPS=false DJANGO_SECRET_KEY=local-only \
DJANGO_ALLOWED_HOSTS=127.0.0.1,localhost \
uv run uvicorn openladder.asgi:application --port 8000 --lifespan off
```

and open <http://127.0.0.1:8000/play>. Start the matchmaker the same way to
play matches. With both running, the smoke test plays a whole match through
the API, as CI does:

```sh
uv run scripts/smoke.py http://127.0.0.1:8000
```

It leaves two new users and their match in the database, so never run it
against a production database.

## Source code

OpenLadder is licensed under the GNU AGPL. If you run a modified copy for
other people, you must offer them its source code (section 13 of the license).
The app's "Source code" link points at the upstream repository; build with
`VITE_SOURCE_URL=https://example.org/your-fork pnpm --dir frontend build` to
point it at yours.
