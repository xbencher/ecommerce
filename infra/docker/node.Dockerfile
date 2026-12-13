# syntax=docker/dockerfile:1.12
# Next.js app image (web | admin). Build from the repo root:
#   docker build -f infra/docker/node.Dockerfile --build-arg APP=web .
ARG NODE_IMAGE=node:22-alpine@sha256:2dcba0c1231f6aeb65339ab6c76a46f4c1e5f697de5a48243abdcbf50edbc498
ARG RUNTIME_IMAGE=gcr.io/distroless/nodejs22-debian13:nonroot@sha256:985b7a195968208e02e7af9713e0941b395b71a0cc861f218991076a73a28533

FROM ${NODE_IMAGE} AS deps
WORKDIR /repo
ENV PNPM_HOME=/pnpm COREPACK_ENABLE_DOWNLOAD_PROMPT=0
RUN corepack enable
COPY package.json pnpm-lock.yaml pnpm-workspace.yaml ./
COPY apps/web/package.json apps/web/
COPY apps/admin/package.json apps/admin/
COPY packages/api-client/package.json packages/api-client/
COPY packages/auth/package.json packages/auth/
COPY packages/config/package.json packages/config/
COPY packages/ui/package.json packages/ui/
RUN --mount=type=cache,id=pnpm-store,target=/pnpm/store \
    pnpm config set store-dir /pnpm/store && pnpm install --frozen-lockfile

FROM deps AS build
ARG APP
# Public, non-secret values baked into statically rendered pages; validated by src/env.ts.
ARG BRAND_NAME
ARG SITE_URL=http://localhost:3000
ARG ADMIN_URL=http://localhost:3001
ARG API_INTERNAL_URL=http://api:8000
# Turnstile site keys are public by design (they are rendered into the page).
ARG TURNSTILE_SITE_KEY
# "cloudflare" behind the Cloudflare zone (edge image resizing); empty locally.
ARG IMAGE_CDN=
ENV NODE_ENV=production NEXT_TELEMETRY_DISABLED=1 \
    BRAND_NAME=${BRAND_NAME} SITE_URL=${SITE_URL} ADMIN_URL=${ADMIN_URL} API_INTERNAL_URL=${API_INTERNAL_URL} \
    TURNSTILE_SITE_KEY=${TURNSTILE_SITE_KEY} IMAGE_CDN=${IMAGE_CDN}
COPY . .
RUN test -n "${APP}" && pnpm --filter "@repo/${APP}" build

FROM ${RUNTIME_IMAGE} AS runtime
ARG APP
WORKDIR /app
# Root-owned and read-only to the runtime user: a compromised process cannot rewrite the app.
# The only writable path is the .next/cache tmpfs (infra/docker-compose.yml).
COPY --from=build /repo/apps/${APP}/.next/standalone ./
COPY --from=build /repo/apps/${APP}/.next/static ./apps/${APP}/.next/static
WORKDIR /app/apps/${APP}
ENV NODE_ENV=production NEXT_TELEMETRY_DISABLED=1 HOSTNAME=0.0.0.0
USER nonroot
# Distroless entrypoint is node itself.
CMD ["server.js"]
