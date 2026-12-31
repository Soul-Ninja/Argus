FROM node:22-bookworm-slim
WORKDIR /app
ENV NEXT_TELEMETRY_DISABLED=1
COPY package.json pnpm-lock.yaml pnpm-workspace.yaml ./
COPY apps/web/package.json apps/web/
RUN corepack enable && pnpm install --frozen-lockfile --filter @argus/web
COPY apps/web apps/web
RUN pnpm --dir apps/web build
USER node
WORKDIR /app/apps/web
CMD ["node_modules/.bin/next", "start", "--hostname", "0.0.0.0"]
