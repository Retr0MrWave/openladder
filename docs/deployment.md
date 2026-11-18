# Deployment

How to run OpenLadder in production. The supported setup is
[Docker Compose](#docker-compose) on one Linux server: it brings the app, the
matchmaker, PostgreSQL, Redis and a TLS proxy up with one command.
[Without Docker](#without-docker) explains how to run the same processes
yourself.

## What runs

- **The app server**: [uvicorn](https://www.uvicorn.org/) serving
  `openladder.asgi:application`. It answers everything: the API under
  `/api/`, the admin under `/admin/`, static files under `/static/`, the
  health check at `/healthz`, the live-updates WebSocket at `/ws/v1/live`,
  and the SvelteKit app from `frontend/build/`. No Node.js runs on the
  server.
- **The matchmaker**: `manage.py run_matchmaker`. Run exactly one, next to the
  app server.
- **A reverse proxy** in front, such as Caddy or nginx. It terminates TLS and
  passes every request to the app server, WebSockets included.
- **A database**: PostgreSQL, or a SQLite file for a small site without
  Docker.
- **Redis**, optionally: it carries [live updates](live-updates.md) from
  the matchmaker and every app server process to the open pages, and keeps
  the login and registration rate limits' counters, so that every process
  shares them. The site works without it: pages then poll for changes, which
  shows them a few seconds later.

The app's paths, such as `/play` or `/matches/7`, all get the app's page
(`frontend/build/200.html`), and the app's router takes over in the browser.
Paths under `/api/`, `/admin/`, `/static/`, `/_app/`, `/ws/` and `/healthz`, and
paths ending in a file extension, never get that page: if nothing answers
them, they are a plain 404.

The app's scripts and styles have content-hashed names, so browsers cache them
for good. The app's page is checked for changes on every load, so a new
version shows up as soon as the app server restarts.

`GET /healthz` answers `ok` when the app server can reach the database, and
503 `database unavailable` when it can't. It answers plain HTTP from any host
name, so a monitor or a container healthcheck can use it directly.

## Docker Compose

[`compose.yaml`](../compose.yaml) runs six services from one image, which it
builds from your checkout:

```
Internet ──80/443──► caddy (TLS) ──► web (uvicorn: the app, the API, the admin)
                                      │
                     matchmaker ──────┼──► db (PostgreSQL)
                     migrate ─────────┴──► redis (rate-limit counters)
```

- **caddy** gets a certificate for your domain from Let's Encrypt and renews
  it, redirects HTTP to HTTPS, compresses responses and passes requests to
  web. It is the only service that publishes ports.
- **web** is uvicorn with two processes.
- **matchmaker** runs the matchmaker. Never scale it past one.
- **migrate** runs on every `docker compose up`: Django's deploy checks
  (`check --deploy`), then the migrations. Web and the matchmaker start only
  once it has succeeded, so new code never runs on an old schema.
- **db** is PostgreSQL 18. Its data is in the `postgres_data` volume.
- **redis** carries live updates and keeps the rate limits' counters, in
  memory only. When it is down, the site keeps working: pages poll for
  changes, and logging in and registering aren't rate-limited.

Caddy can reach web and nothing else: the other services sit on an internal
network with no route out. Web, the matchmaker and migrate run as an
unprivileged user, with no Linux capabilities and a read-only filesystem.

### Requirements

- A Linux server with [Docker Engine](https://docs.docker.com/engine/install/)
  27 or later and its Compose plugin (`docker compose`)
- 1 vCPU and 1 GB of memory for a small community. Building the image on the
  server needs more memory than running it: add 1–2 GB of swap.
- A domain name whose A record points at the server, and its AAAA record too
  if the server has IPv6
- Ports 80 and 443 open to the internet (and 443/UDP for HTTP/3, optionally).
  Caddy uses both to get its certificate, and port 80 to redirect visitors to
  HTTPS.

Docker 27 gives the network between Caddy and the internet IPv6 addresses of
its own, so that Caddy sees each IPv6 visitor's real address. With an older
Docker, or with `ip6tables` turned off in Docker's `daemon.json`, don't publish
an AAAA record: Docker would hand every IPv6 visitor to Caddy as one address,
so they would share one rate limit and the logs couldn't tell them apart.

### Installing

```sh
git clone https://github.com/Retr0MrWave/openladder.git
cd openladder
cp deploy/env.example .env
chmod 600 .env
```

Fill in `.env`: your domain as `OPENLADDER_DOMAIN`, and a long random
`DJANGO_SECRET_KEY` and `POSTGRES_PASSWORD`, each generated with:

```sh
python3 -c "import secrets; print(secrets.token_urlsafe(50))"
```

Keep `COMPOSE_PROJECT_NAME=openladder`, unless another copy of OpenLadder
runs on this server (see [Several sites on one server](#several-sites-on-one-server)).
Then build and start the stack, and create an admin account:

```sh
docker compose up -d --build
docker compose exec web python manage.py createsuperuser
```

The first build takes a few minutes. `docker compose ps` shows each service's
state: once web is `healthy`, open `https://<your domain>`. Add games and
queues in the admin at `https://<your domain>/admin/`, or start from the demo
ones with `docker compose exec web python manage.py seed_demo`.

`docker compose logs -f web matchmaker` follows the logs. Docker keeps them
per container and rotates them by itself.

### Configuration

The settings come from `.env`, next to `compose.yaml`. After changing one,
`docker compose up -d` recreates the containers it concerns.

| Variable | Default | |
|---|---|---|
| `OPENLADDER_DOMAIN` | required | The host name people use. Caddy gets the certificate for it, and Django accepts only requests for it. |
| `DJANGO_SECRET_KEY` | required | Signs sessions and other tokens. Keep it secret; changing it signs everyone out, unless you [rotate it](#rotating-the-secret-key). |
| `POSTGRES_PASSWORD` | required | The database's password. Only the first `up` sets it: to change it later, change it in PostgreSQL too. |
| `COMPOSE_PROJECT_NAME` | `openladder` | Names this site's containers, volumes and image. Changing it later starts from an empty database: the old volume stays under the old name. |
| `WEB_CONCURRENCY` | `2` | The app server's processes. |
| `OPENLADDER_THROTTLE_LOGIN` | `30/minute` | Logins per client address, with the API and the admin's login form counted together. |
| `OPENLADDER_THROTTLE_REGISTER` | `60/hour` | Registrations per client address. |
| `DJANGO_HSTS_SECONDS` | `31536000` (a year) | How long browsers remember to use only HTTPS for this host. |
| `DJANGO_SECRET_KEY_FALLBACKS` | empty | Old secret keys, still accepted while you rotate the key, comma-separated. |
| `DJANGO_CSRF_TRUSTED_ORIGINS` | empty | Other origins allowed to send forms and API requests, such as `https://other.example.org`. Only for a site reached under more than one origin. |
| `DJANGO_LOG_LEVEL` | `INFO` | How much OpenLadder itself logs. |
| `VITE_SOURCE_URL` | the upstream repository | Where the app's "Source code" link points ([Source code](#source-code)). It is built into the app, so run `docker compose up -d --build` after changing it. |

The rate limits are generous because players on one network (a LAN event, a
shared flat, a university) share one address: forty people signing in at the
start of an event must not lock each other out. Write a limit as `N/second`, `N/minute`, `N/hour` or `N/day`.
Short units such as `30/min` or `30/m` work too, and `5/10minutes` means 5
every 10 minutes. migrate checks the limits on every `up`: if one isn't valid
(`openladder.E003`), it fails, and web and the matchmaker don't start.

`compose.yaml` sets these itself; don't set them in `.env`: `DJANGO_DEBUG`
(always `false`), `DJANGO_ALLOWED_HOSTS` (from `OPENLADDER_DOMAIN`),
`DATABASE_URL`, `REDIS_URL` and `FORWARDED_ALLOW_IPS`.

### Updating

```sh
git pull --ff-only
docker compose build                         # the site keeps running meanwhile
mkdir -p -m 700 ~/openladder-backups
docker compose exec -T db pg_dump -U openladder -Fc openladder \
  > ~/openladder-backups/openladder-$(date +%F-%H%M).dump
docker compose stop matchmaker web           # no old code runs on the new schema
docker compose up -d                         # migrate, then the new web and matchmaker
```

The site is down from the `stop` until the new web is healthy: the time the
migrations take, plus about 20 seconds. Open pages carry on by themselves once
it is back.

Stopping web and the matchmaker first matters: Compose stops an old container
as soon as it has created the new one, without waiting for migrate to finish,
so the old code could otherwise run on the new schema while the migrations
run.

If migrate fails, web and the matchmaker stay stopped, and
`docker compose logs migrate` says why. The migrations before the failing one
stay applied. Either fix the problem and run `docker compose up -d` again, or
[restore the dump](#restoring) and check out the release you had before.

Read the release notes before you update. Some updates need an extra step
while the matchmaker is stopped, such as replaying the match history with
`recompute_ratings`. For those, run the migrations by themselves after the
`stop`, then the step, then start the rest:

```sh
docker compose run --rm migrate
docker compose run --rm migrate python manage.py recompute_ratings
docker compose up -d
```

`docker compose pull caddy db redis` followed by `docker compose up -d` gets
the latest patch releases of Caddy, PostgreSQL and Redis. A new major version
of PostgreSQL can't read the old one's data, so a release that moves to one
says so in its notes, and the update goes through a dump: dump as above, stop
the whole stack with `docker compose down` (never with `-v`), `git pull`,
start the new database alone and [restore](#restoring) into it, then
`docker compose up -d --build`. PostgreSQL 18 and later keep each major
version's data in a directory of its own in the volume, so the new version
starts with an empty database next to the old data.

### Backups

The database is the only state to back up, with two files that are hard to
replace: `.env` (the secret key and the database password) and, to a lesser
degree, the `caddy_data` volume (the certificates; Let's Encrypt limits how
often you can get new ones).

Keep dumps outside the checkout, in a directory only you can read:

```sh
mkdir -p -m 700 ~/openladder-backups
docker compose exec -T db pg_dump -U openladder -Fc openladder \
  > ~/openladder-backups/openladder-$(date +%F).dump
```

`.gitignore` and `.dockerignore` leave out `*.dump` files and `backups/`
directories anyway, so a dump left in the checkout reaches neither git nor an
image. To back up every night at 3:30 and keep two weeks of dumps, add a line
like this, with your checkout's path, with `crontab -e` as a user who can run
`docker`:

```
30 3 * * * cd /srv/openladder && docker compose exec -T db pg_dump -U openladder -Fc openladder > "$HOME/openladder-backups/openladder-$(date +\%F).dump" && find "$HOME/openladder-backups" -name 'openladder-*.dump' -mtime +14 -delete
```

Copy the dumps to another machine too: a backup on the same disk doesn't
survive the disk.

> [!CAUTION]
> `docker compose down -v` deletes the volumes, and with them the database.
> Never use `-v` outside a throwaway stack, and never in a checkout whose
> `COMPOSE_PROJECT_NAME` is the same as the production site's.

#### Restoring

Into a new stack (a new server, or a checkout with an unused
`COMPOSE_PROJECT_NAME`), with `.env` copied from the old one: start the
database alone, restore, then start the rest.

```sh
docker compose up -d --wait db
docker compose exec -T db pg_restore -U openladder -d openladder --no-owner \
  < ~/openladder-backups/openladder-2026-11-18.dump
docker compose up -d --build
```

To restore over an existing database instead, stop everything else first
(`docker compose stop caddy web matchmaker`) and add `--clean --if-exists` to
`pg_restore`, which drops the tables before restoring them.

### Rotating the secret key

1. In `.env`, move the current key to `DJANGO_SECRET_KEY_FALLBACKS` and set a
   new `DJANGO_SECRET_KEY`.
2. `docker compose up -d`.
3. Two weeks later, when the sessions signed with the old key have expired,
   empty `DJANGO_SECRET_KEY_FALLBACKS` and `docker compose up -d` again.

Nobody is signed out on the way. If the old key leaked, skip the fallback:
everyone has to sign in again, but nobody can use the old key any more.

### Your own reverse proxy

To use a proxy you already run on this server instead of Caddy, copy
[`deploy/compose.own-proxy.yaml`](../deploy/compose.own-proxy.yaml) to
`compose.override.yaml` next to `compose.yaml`; Compose reads it by itself.
It turns Caddy off and publishes web on `127.0.0.1:8000` only. Then point the
proxy at `http://127.0.0.1:8000`. It must pass the `Host` header on, set
`X-Forwarded-Proto`, **replace** `X-Forwarded-For` with the client's address,
and pass WebSockets on, for the [live updates](live-updates.md) at
`/ws/v1/live`. With nginx, inside the `server` block that has your
certificate:

```nginx
location / {
    proxy_pass http://127.0.0.1:8000;
    proxy_set_header Host $host;
    proxy_set_header X-Forwarded-Proto $scheme;
    # Replace, never append ($proxy_add_x_forwarded_for): a client must not choose its own address
    proxy_set_header X-Forwarded-For $remote_addr;
    # WebSockets: the live updates
    proxy_http_version 1.1;
    proxy_set_header Upgrade $http_upgrade;
    proxy_set_header Connection $connection_upgrade;
}
```

and, in the `http` block (once per server: other sites may share it):

```nginx
map $http_upgrade $connection_upgrade {
    default upgrade;
    ''      close;
}
```

nginx closes a WebSocket that has been silent for 60 seconds
(`proxy_read_timeout`); the app server pings every 25, so the default is
fine.

Requests reach web through Docker's port forwarding, so they come from the
gateway of web's network. The override fixes that network's subnet
(`172.31.250.0/24`) and makes web trust forwarded headers from it only. If the
subnet collides with a network on your server, change it in both places in
the file. For a proxy on another machine, publish web's port on a private
interface instead of `127.0.0.1`, and add the proxy's address to
`FORWARDED_ALLOW_IPS`, comma-separated. Never publish web's port on a public
interface, and never set `FORWARDED_ALLOW_IPS` to `*` behind your own proxy:
anyone could then choose their own address, and with it get round the rate
limits.

### Several sites on one server

A staging site next to production, for example: use a separate checkout, with
its own `.env`, its own `COMPOSE_PROJECT_NAME` and its own
`OPENLADDER_DOMAIN`. Its containers, volumes and image are then its own.

Only one program can listen on ports 80 and 443, and each stack's Caddy
serves only its own site. So run both stacks with the
[own-proxy override](#your-own-reverse-proxy), behind one proxy installed on
the server itself, such as nginx or Caddy, that sends each domain to its
stack's port. In the second checkout's `compose.override.yaml`, publish web on
another port (`127.0.0.1:8001:8000`) and give the edge network another subnet
(`172.31.251.0/24`, in both places). Don't point one stack's Caddy at the
other's port instead: inside the Caddy container, `127.0.0.1` is the container
itself, not the server.

### Trying the stack on your own machine

With `OPENLADDER_DOMAIN=localhost`, Caddy makes its own certificate instead of
asking Let's Encrypt, so the stack runs on a laptop too. Browsers warn about
that certificate; `curl` needs `-k`. The smoke test plays a whole match
through Caddy, as CI does:

```sh
docker compose exec web python manage.py seed_demo
uv run scripts/smoke.py https://localhost --insecure
```

With `OPENLADDER_THROTTLE_LOGIN=5/minute` in `.env`, `--check-throttle 5`
also checks the rate limit behind Caddy. The smoke test leaves two new users
and their match in the database, so never run it against a production site.
`docker compose down -v` removes such a throwaway stack with its data.

### Troubleshooting

- **Every page redirects to itself.** The app server doesn't trust the proxy,
  so it sees every request as plain HTTP and redirects it to HTTPS. Behind your
  own proxy, check `FORWARDED_ALLOW_IPS` and that the proxy sets
  `X-Forwarded-Proto`.
- **400 Bad Request on every page.** The request's host isn't
  `OPENLADDER_DOMAIN`, or your proxy doesn't pass the `Host` header on.
- **403 `csrf_failed` on every form.** The site is reached under another
  origin than `https://<OPENLADDER_DOMAIN>`, or a proxy changes the `Host`
  header. A second origin needs `DJANGO_CSRF_TRUSTED_ORIGINS`.
- **No certificate.** Check that the domain's DNS records point at this
  server and that ports 80 and 443 are open; `docker compose logs caddy` says
  what Let's Encrypt answered.
- **web isn't healthy, or migrate exited with an error.** `docker compose ps
  --all` shows which service, and `docker compose logs migrate web` why.
  migrate runs `check --deploy` first: fix what it reports.
- **"Rate limits are off" in the logs.** Redis is down, or, if the message
  names `THROTTLE_RATES`, a rate limit setting isn't valid (`manage.py check`
  says which). The site keeps working, without rate limits on logging in and
  registering, until it is fixed.
- **Changes show up only after a few seconds, such as "match found".** Live
  updates aren't reaching the page, which polls instead. In the browser's
  developer tools, the Network tab's WS filter shows the socket to
  `/ws/v1/live`. If it closes with 4503, `REDIS_URL` isn't set. If it never
  connects, your own proxy doesn't pass WebSockets on
  ([Your own reverse proxy](#your-own-reverse-proxy)). "Couldn't publish live
  updates" in the logs means that Redis is down.
  [Live updates](live-updates.md#when-things-go-wrong) has the rest.
- **Every visitor logs in from the same `172.…` or `fd…` address, and one
  person's failed logins lock everyone else out.** Something between the
  visitors and Caddy hides their addresses: IPv6 visitors on an older Docker
  (see [Requirements](#requirements)), or a CDN or another proxy in front of
  Caddy (below).

**A CDN in front of Caddy** isn't supported as it is: every visitor would get
the CDN's addresses, and so share one rate limit. To support one, tell Caddy
which addresses are the CDN's and which header carries the visitor's address,
in [`deploy/Caddyfile`](../deploy/Caddyfile)'s global options
(`servers { trusted_proxies static <the CDN's ranges>; client_ip_headers <its
header> }`), and make it send that address alone (`header_up X-Forwarded-For
{client_ip}` inside `reverse_proxy`): web takes the first address Caddy sends.
Then check the rate limit as below.

**Checking the rate limit by hand.** Failed logins that each claim another
address in `X-Forwarded-For` must still get 429 after the limit (30 a minute
by default). The address you run this from can't log in for up to a minute
afterwards, nor can anyone who shares it:

```sh
SITE=https://ladder.example.org
curl -s -c /tmp/ol-cookies "$SITE/api/v1/auth/csrf" > /dev/null
TOKEN=$(awk '$6 == "csrftoken" { print $7 }' /tmp/ol-cookies)
for i in $(seq 31); do
  curl -s -o /dev/null -w '%{http_code} ' -b /tmp/ol-cookies \
    -H "X-CSRFToken: $TOKEN" -H "Origin: $SITE" -H "X-Forwarded-For: 198.51.100.$i" \
    -H 'Content-Type: application/json' \
    -d '{"username": "nobody", "password": "wrong"}' "$SITE/api/v1/auth/login"
done
```

It prints 400 for each failed login, and 429 once the limit is reached. The
limit counts per minute of the clock, so if the minute turns during the loop,
more logins get through: run it again.

### Security notes

- Only Caddy is reachable from outside, and Caddy can reach only web.
- `.env` holds the secrets: keep it readable by you alone (`chmod 600 .env`)
  and out of backups that others can read.
- The admin is at `/admin/`. Its login form counts against the same limit as
  the app's (30 attempts a minute per address by default).
- The rate limits slow down password guessing from one address, but don't
  stop a flood of requests from many: that needs a CDN or a firewall in front.
- Players can't change or reset their own password in the app yet. Until they
  can, staff reset it for them in the admin (**Users**, then **Reset
  password**), or with
  `docker compose exec web python manage.py changepassword USERNAME`.
- A modified copy that serves other people must offer them its source code
  ([Source code](#source-code)).

## Without Docker

You can also run the processes yourself, under a service manager such as
systemd.

### Requirements

- [uv](https://docs.astral.sh/uv/getting-started/installation/)
- [Node.js](https://nodejs.org/) 24 or later and
  [pnpm](https://pnpm.io/installation), to build the app. You can build it on
  another machine and copy `frontend/build/` over instead.
- A domain name, and a reverse proxy with a TLS certificate for it
- PostgreSQL, or nothing for a SQLite file
- Redis, optionally

A SQLite file is fine for a small community: the app server and the
matchmaker share it on one machine. Without Redis, [live
updates](live-updates.md) are off, so pages show changes a few seconds later,
and each app server process counts the rate limits on its own, so the limits
are in effect a little higher.

### Configuration

Settings come from environment variables, or from a `.env` file in the project
root. [`.env.example`](../.env.example) lists them all; for production, set:

```sh
DJANGO_DEBUG=false
DJANGO_SECRET_KEY=...                       # a long random string, kept secret
DJANGO_ALLOWED_HOSTS=ladder.example.com     # the site's host name(s), comma-separated
DATABASE_URL=postgres://openladder:PASSWORD@127.0.0.1:5432/openladder   # or leave it out for SQLite
REDIS_URL=redis://127.0.0.1:6379/0          # optional: live updates, shared rate limits
```

Generate a secret key with
`uv run python -c "from django.core.management.utils import get_random_secret_key as k; print(k())"`.
If you start from a copy of `.env.example`, change its `DJANGO_DEBUG=true`.
Without `DATABASE_URL`, the database is `db.sqlite3` in the project root; point
it at another SQLite file with `sqlite:////var/lib/openladder/db.sqlite3`.
[Configuration](#configuration) above describes the other settings.

Without debug mode, HTTPS is on by default: plain HTTP requests are redirected
to HTTPS, the session and CSRF cookies are marked `Secure`, and responses carry
an HSTS header telling browsers to use only HTTPS for this host for a year.

- `DJANGO_HSTS_SECONDS` changes that year. Use something short, such as
  `3600`, until you know HTTPS works, because browsers remember the header.
  The header doesn't cover subdomains and doesn't ask for preloading; those
  are for whoever owns the domain to decide.
- `DJANGO_HTTPS=false` turns all of this off. Only use it to try a production
  build on `http://localhost`.

### Running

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

`check --deploy` reports a missing app build (`openladder.E001`), an empty
`static/` directory (`openladder.E002`), a rate limit setting that isn't valid
(`openladder.E003`, which `migrate` and `run_matchmaker` check too) or a
missing `REDIS_URL` (`openladder.W010`, a warning: no live updates), as well
as Django's own security warnings. Fix what it reports before you go on. The
app server doesn't run these checks, so run `check --deploy` again after you
change a setting.

uvicorn's `--workers` sets how many processes answer requests; two suit a
small server. `--lifespan off` skips a startup step that Django doesn't use.
The matchmaker's options are in the README's
[Running the matchmaker](../README.md#running-the-matchmaker).

Players can't change or reset their own password in the app yet. Until they
can, staff reset it for them in the admin (**Users**, then **Reset password**)
or with `uv run --no-dev manage.py changepassword USERNAME`.

#### Keeping it running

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

Both read the settings from `/srv/openladder/.env`. With SQLite, their user
needs write access to the database file and its directory. With PostgreSQL or
Redis on the same machine, add their units (such as `postgresql.service`) to
`After=`. The matchmaker stops after its current tick when systemd sends it
SIGTERM.

#### The reverse proxy

TLS belongs to a reverse proxy on the same machine. It must pass the `Host`
header on, set `X-Forwarded-Proto`, and **replace** `X-Forwarded-For` with the
client's address, never append to it. uvicorn trusts those headers only from
`127.0.0.1` and `::1` (the default of its `FORWARDED_ALLOW_IPS`), so with the
proxy on the same machine, Django sees that requests came over HTTPS and from
the right address.

[Caddy](https://caddyserver.com/) does all of this by default, WebSockets
included, and gets a certificate for you:

```caddyfile
ladder.example.com {
	reverse_proxy 127.0.0.1:8000
}
```

With nginx, use the `location` block and the `map` from
[Your own reverse proxy](#your-own-reverse-proxy): the `location` block goes
inside the `server` block that has your certificate.

If pages end in a redirect loop, the proxy doesn't set `X-Forwarded-Proto`, or
it isn't on the same machine.

### Updating without Docker

```sh
# Stop the matchmaker first
git pull --ff-only
pnpm --dir frontend install --frozen-lockfile && pnpm --dir frontend build
uv sync --locked --no-dev
uv run --no-dev manage.py collectstatic --noinput --clear
uv run --no-dev manage.py migrate
# Restart the app server, then start the matchmaker
```

Back up the database before you migrate, to a directory outside the checkout.
`sqlite3 db.sqlite3 ".backup '/var/backups/openladder.sqlite3'"` copies a
SQLite database safely while the app server runs; for PostgreSQL, use
`pg_dump -Fc` as in [Backups](#backups). Read the release notes too: some
updates need an extra step while the matchmaker is stopped, such as
`manage.py recompute_ratings`.

A new app build takes effect only when the app server restarts: each process
reads the build when it starts, so that the page and the files it refers to
always come from the same build. Until the restart, pages loaded after the
build has started fail to load, because the build replaces the old files. To
avoid that gap, build in a second checkout and move its `frontend/build` into
place right before the restart.

### Trying a production build locally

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
The app's "Source code" link points at the upstream repository. To point it at
yours, set `VITE_SOURCE_URL=https://example.org/your-fork` in `.env` and run
`docker compose up -d --build`, or, without Docker, build with
`VITE_SOURCE_URL=https://example.org/your-fork pnpm --dir frontend build`.
A `frontend/.env` file doesn't reach the Docker build: set it in the `.env`
next to `compose.yaml`.
