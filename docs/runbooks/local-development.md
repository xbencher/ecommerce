# Local development

## Prerequisites

- Docker Desktop, Node 22.21 (`nvm use`), `corepack enable`, uv (`pip install --user uv`).
- `pnpm install` and `uv sync --all-packages`.

## Full stack in Docker

```sh
sh infra/scripts/init-env.sh
docker compose up --build -d --wait
docker compose ps
docker compose logs -f api
```

Use `127.0.0.1` rather than `localhost`: another process bound to `::1` can shadow the ports.

## Native apps with hot reload

Expose Postgres and Redis on loopback (dev override only, never in deployed envs):

```sh
docker compose -f infra/docker-compose.yml -f infra/docker-compose.dev.yml --env-file .env up -d postgres redis
```

Then, with the variables from `.env` exported:

```sh
set -a; . ./.env; set +a
export DATABASE_URL="postgresql+asyncpg://commerce_app:$POSTGRES_APP_PASSWORD@127.0.0.1:5432/$POSTGRES_DB"
export REDIS_URL="redis://app:$REDIS_PASSWORD@127.0.0.1:6379/0"
export CORS_ALLOWED_ORIGINS="$SITE_URL,$ADMIN_URL" API_INTERNAL_URL=http://127.0.0.1:8000
uv run uvicorn commerce_api.main:create_app_from_env --factory --reload
pnpm --filter @repo/web dev        # needs ports 3000/3001 free
```

Restore isolation afterwards: `docker compose up -d postgres redis`.

## Integration tests against live services

```sh
TEST_DATABASE_URL="postgresql+asyncpg://commerce_app:$POSTGRES_APP_PASSWORD@127.0.0.1:5432/commerce" \
TEST_REDIS_URL="redis://app:$REDIS_PASSWORD@127.0.0.1:6379/1" uv run pytest --cov
```

## Security scans locally

See the commands in `.github/workflows/ci.yml` (`sast`, `images`, `dast` jobs); all scanners
run from digest-pinned images, so the only requirement is Docker.

## Recovering from a full disk

Docker Desktop's VM can corrupt image layers if the host disk fills during a build. Symptoms:
`input/output error` on blobs, or `ImportError` from truncated files in a container. Fix:
`docker desktop restart`, then `docker compose build --no-cache`. Reclaim space with
`docker builder prune` (build cache is fully regenerable).
