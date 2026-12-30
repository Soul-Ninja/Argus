# The disposable runner. It holds no credentials, and container.py decides what it may do.
FROM node:22-bookworm-slim AS node
WORKDIR /app
COPY package.json pnpm-lock.yaml pnpm-workspace.yaml ./
COPY apps/web/package.json apps/web/
RUN corepack enable && pnpm install --frozen-lockfile --filter argus

FROM python:3.12-slim-bookworm
COPY --from=ghcr.io/astral-sh/uv:0.12.19 /uv /usr/local/bin/uv
COPY --from=node /usr/local/bin/node /usr/local/bin/node
WORKDIR /app
ENV PLAYWRIGHT_BROWSERS_PATH=/browsers PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 \
    PYTHONPATH=/app/services/worker:/app/fixtures PATH=/app/.venv/bin:$PATH
COPY pyproject.toml uv.lock ./
# The versions come from the lockfile, so the browser matches the one used on the host.
RUN uv sync --frozen --no-dev --no-install-project --no-cache --python /usr/local/bin/python
# Playwright's own Node needs libatomic1 before it can install anything else.
RUN apt-get update && apt-get install --yes --no-install-recommends libatomic1 \
    && playwright install --with-deps --only-shell chromium && rm -rf /var/lib/apt/lists/*
COPY --from=node /app/node_modules node_modules
COPY package.json ./
COPY services/worker services/worker
COPY fixtures fixtures
RUN mkdir .spec-check
ENV HOME=/tmp
USER 10001:10001
