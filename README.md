# [BRAND_NAME] — luxury customizable commerce

Monorepo for the storefront, admin portal, API and background worker.

| Path                  | What                                                                   |
| --------------------- | ---------------------------------------------------------------------- |
| `apps/web`            | Next.js storefront (App Router, strict TS)                             |
| `apps/admin`          | Next.js admin portal (separate app, `admin.` subdomain, never indexed) |
| `apps/api`            | FastAPI service (`commerce_api`)                                       |
| `apps/worker`         | arq background worker (`commerce_worker`)                              |
| `packages/api-client` | OpenAPI-generated types + typed `openapi-fetch` client                 |
| `packages/ui`         | Design system: tokens, Ivory/Noir themes, Tailwind v4, components      |
| `packages/config`     | Shared strict `tsconfig` and ESLint flat configs                       |
| `infra/`              | Dockerfiles, Compose (base / dev / prod), Postgres + Redis bootstrap   |
| `docs/`               | ADRs, runbooks, security status                                        |

The brand name is one value: `BRAND_NAME` in `.env`.

## Quick start (Docker)

```sh
sh infra/scripts/init-env.sh      # creates .env with random secrets (never committed)
docker compose up --build -d --wait
```

| Service                           | URL                                |
| --------------------------------- | ---------------------------------- |
| Storefront                        | http://127.0.0.1:3000              |
| Styleguide (tokens, components)   | http://127.0.0.1:3000/styleguide   |
| Admin                             | http://127.0.0.1:3001              |
| API docs (non-deployed envs only) | http://127.0.0.1:8000/docs         |
| API readiness                     | http://127.0.0.1:8000/health/ready |

Migrations run automatically (the one-shot `migrate` service) before the API starts. Load the
demo catalog (development/staging only):

```sh
docker compose exec api python -m commerce_api.seed
```

Postgres and Redis sit on an internal-only network and are not reachable from the host.
For native development see [docs/runbooks/local-development.md](docs/runbooks/local-development.md).

## Checks

```sh
pnpm check                          # prettier, eslint, tsc, vitest
uv run ruff check apps && uv run mypy && uv run pytest --cov
pnpm gen:api                        # regenerate the typed API client after API changes
pnpm --filter @repo/ui gen:tokens   # regenerate tokens.css after editing packages/ui/src/tokens.ts
uv run pre-commit install           # run the same gates on every commit
```

CI (`.github/workflows/ci.yml`) adds: OpenAPI client drift check, `pnpm audit`, `pip-audit`,
Semgrep, gitleaks, Trivy (images + config), OWASP ZAP baseline and Schemathesis.

## Toolchain

Node 22.21 (`.nvmrc`), pnpm 10 (via corepack), Python 3.12, uv. Versions are pinned exactly;
both package managers refuse releases younger than 7 days (see ADR 0002).
