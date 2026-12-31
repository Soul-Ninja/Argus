# The API and the worker. Neither opens a website: that happens in the runner image, which the worker builds.
FROM python:3.12-slim-bookworm
COPY --from=ghcr.io/astral-sh/uv:0.12.19 /uv /usr/local/bin/uv
COPY --from=docker:29-cli /usr/local/bin/docker /usr/local/bin/docker
COPY --from=docker:29-cli /usr/local/libexec/docker/cli-plugins/docker-buildx /usr/local/libexec/docker/cli-plugins/docker-buildx
WORKDIR /app
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 HOME=/tmp ARTIFACT_ROOT=/data/artifacts \
    PYTHONPATH=/app/services/api:/app/services/worker:/app/fixtures PATH=/app/.venv/bin:$PATH
COPY pyproject.toml uv.lock ./
RUN uv sync --frozen --no-dev --no-install-project --no-cache --python /usr/local/bin/python
# The worker builds the runner image from these, so they match the sources in the repository.
COPY .dockerignore package.json pnpm-lock.yaml pnpm-workspace.yaml ./
COPY apps/web/package.json apps/web/
COPY fixtures fixtures
COPY services services
RUN mkdir -p /data/artifacts && chown -R 10001:10001 /data
USER 10001:10001
