# syntax=docker/dockerfile:1
# The OpenLadder image: the app server (the default command), the matchmaker and the one-shot
# migrations all run from it. compose.yaml builds it; docs/deployment.md explains the setup.

# 1. The SvelteKit app (frontend/build/). No Node.js at runtime.
FROM node:25-slim AS spa
WORKDIR /src/frontend
COPY frontend/package.json frontend/pnpm-lock.yaml frontend/pnpm-workspace.yaml ./
# The pnpm version in package.json's packageManager field (Node.js 25+ no longer bundles Corepack)
RUN npm install --global "pnpm@$(node -p "require('./package.json').packageManager.split('@')[1]")"
RUN --mount=type=cache,id=pnpm-store,target=/root/.local/share/pnpm/store \
    pnpm install --frozen-lockfile
COPY frontend/ ./
# The app's "Source code" link, which the build reads from the environment. A modified copy that
# serves other people must point it at its own source (AGPL section 13); empty means upstream
ARG VITE_SOURCE_URL=""
RUN pnpm build

# 2. The Python app
FROM python:3.15-slim-trixie
# The uv version that .pre-commit-config.yaml pins
COPY --from=ghcr.io/astral-sh/uv:0.13.5 /uv /usr/local/bin/uv
ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy UV_PYTHON_DOWNLOADS=never \
    PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 PATH="/app/.venv/bin:$PATH"
WORKDIR /app
# The locked runtime dependencies only, in a layer of their own that code changes don't rebuild
RUN --mount=type=cache,target=/root/.cache/uv \
    --mount=type=bind,source=uv.lock,target=uv.lock \
    --mount=type=bind,source=pyproject.toml,target=pyproject.toml \
    --mount=type=bind,source=.python-version,target=.python-version \
    uv sync --locked --no-dev --no-install-project
COPY manage.py ./
COPY openladder/ openladder/
COPY matchmaking/ matchmaking/
COPY --from=spa /src/frontend/build/ frontend/build/
# The key exists only for this command; it doesn't stay in the image's environment
RUN DJANGO_SECRET_KEY=collectstatic-only python manage.py collectstatic --noinput \
 && python -m compileall -q openladder matchmaking
RUN useradd --system --uid 10001 --no-create-home openladder
USER openladder
EXPOSE 8000
LABEL org.opencontainers.image.source="https://github.com/Retr0MrWave/openladder" \
      org.opencontainers.image.licenses="AGPL-3.0-or-later"
# --workers comes from WEB_CONCURRENCY, and the trusted proxies from FORWARDED_ALLOW_IPS.
# --lifespan off: Django has no startup or shutdown hooks. Requests in flight get 10 seconds to
# finish on shutdown, within compose.yaml's stop_grace_period.
CMD ["uvicorn", "openladder.asgi:application", "--host", "0.0.0.0", "--port", "8000", \
     "--lifespan", "off", "--ws-max-size", "4096", "--no-server-header", \
     "--timeout-graceful-shutdown", "10"]
