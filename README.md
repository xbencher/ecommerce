# GenzCorners — luxury customizable commerce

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

## Run it locally

### 1. Prerequisites

- **Docker Desktop** (or Docker Engine with the Compose plugin), with about 8 GB of memory
  allotted.
- **Git** and **OpenSSL**, which macOS and Linux already have.
- Only for running checks or apps outside Docker: Node 22.21 (`nvm use`), pnpm 10 (via
  `corepack enable`), Python 3.12 and [uv](https://docs.astral.sh/uv/).

### 2. Configure

```sh
git clone https://github.com/xbencher/ecommerce.git && cd ecommerce
sh infra/scripts/init-env.sh
```

This creates `.env` from `.env.example`, filling every password, key and secret with a random
value. It is never committed. The defaults work locally as they are:

- the brand is `BRAND_NAME=GenzCorners`;
- email goes to the bundled Mailpit;
- the human check (Turnstile) uses Cloudflare's always-pass test keys;
- payments are off until you add Razorpay test keys (step 6).

If you already have a `.env` from an older version, compare it with `.env.example` and add any
missing names. Containers refuse to start on a missing value and say which one.

### 3. Start

```sh
docker compose up --build -d --wait
docker compose exec api python -m commerce_api.seed
```

- The first build takes several minutes. Database migrations run on their own before the API
  starts.
- The second command loads the demo catalog (bandanas, mufflers and handbags) and the store
  settings. It is safe to run again.
- Uploads may answer 503 for about a minute after the first start, while the virus scanner
  downloads its signatures.

| What                                 | URL                                |
| ------------------------------------ | ---------------------------------- |
| Storefront                           | http://127.0.0.1:3000              |
| Admin                                | http://127.0.0.1:3001              |
| Mailpit: every email the store sends | http://localhost:8025              |
| Styleguide (tokens, components)      | http://127.0.0.1:3000/styleguide   |
| API docs (local only)                | http://127.0.0.1:8000/docs         |
| API readiness                        | http://127.0.0.1:8000/health/ready |

Use `127.0.0.1` rather than `localhost` for the apps: another program on port 3000 can
shadow `localhost`.

### 4. Create an admin

Admin accounts are never seeded. Create a Super Admin; the password is asked for without
being shown:

```sh
docker compose exec api python -m commerce_api.auth.bootstrap --email you@example.com --name "Your Name"
```

Sign in at http://127.0.0.1:3001. The first sign-in asks you to scan a QR code with an
authenticator app (Google Authenticator, 1Password and so on); every admin must use one.

### 5. Shop

Browse the storefront, personalise the **Atelier Monogram Bandana**, sign up (the
verification email is in Mailpit) and check out. Admin pages control the rest: orders,
design proofs, shipping, refunds, settings, content and staff.

### 6. Payments

- **Without Razorpay:**
  1. In the admin, issue a gift card under **Marketing → Gift cards**.
  2. Apply its code in the bag.
  3. An order the card covers in full is placed with no payment step.
- **With Razorpay test mode:**
  1. Put your `rzp_test_…` key id, key secret and webhook secret in `.env`.
  2. Run `docker compose up -d api worker`.
  3. Pay with Razorpay's test cards or UPI IDs. No real money moves.

### Stop, reset, logs

```sh
docker compose logs -f api worker     # follow logs (also web, admin)
docker compose down                   # stop; data is kept
docker compose down -v                # stop and DELETE all local data (database, uploads)
```

After `down -v`, run step 3 again and create the admin again.

Postgres and Redis sit on an internal-only network and are not reachable from the host. For
apps with hot reload, migrations and integration tests, see
[docs/runbooks/local-development.md](docs/runbooks/local-development.md).

## Tests

```sh
pnpm install && uv sync --all-packages                   # once
pnpm test                                                # web, admin, shared-package unit tests
pnpm --filter @repo/e2e exec playwright install chromium  # once
pnpm --filter @repo/e2e e2e                              # browser journey (stack up and seeded)
sh infra/scripts/restore-drill.sh                        # backup and restore drill
```

The API tests need Postgres and Redis on the host; see "Integration tests against live
services" in the local-development runbook.

Deploying to production: [docs/runbooks/production-deploy.md](docs/runbooks/production-deploy.md).

## Checks

```sh
pnpm check                          # prettier, eslint, tsc, vitest
uv run ruff check apps && uv run mypy && uv run pytest --cov
pnpm gen:api                        # regenerate the typed API client after API changes
pnpm --filter @repo/ui gen:tokens   # regenerate tokens.css after editing packages/ui/src/tokens.ts
uv run pre-commit install           # run the same gates on every commit
```

CI (`.github/workflows/ci.yml`) adds: OpenAPI client drift check, `pnpm audit`, `pip-audit`,
Semgrep, gitleaks, Trivy (images + config), OWASP ZAP baseline, Schemathesis, the
JavaScript budget and the Playwright browser journeys.

## Toolchain

Node 22.21 (`.nvmrc`), pnpm 10 (via corepack), Python 3.12, uv. Versions are pinned exactly;
both package managers refuse releases younger than 7 days (see ADR 0002).
