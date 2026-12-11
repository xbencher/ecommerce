# 0004 — Container hardening and network topology

**Decision.**

- Multi-stage builds. Node apps run on **distroless** `nodejs22-debian13:nonroot` (Next.js
  standalone output). Python images are `python:3.12-slim` with pip removed, uid 10001.
- Every service: non-root user, `read_only: true`, `cap_drop: [ALL]`, `no-new-privileges`,
  `init`, healthcheck, CPU/memory limits, rotated json logs. Writable paths are tmpfs.
- Networks: `backend` is `internal: true` (Postgres, Redis, API, worker; **no egress**);
  `edge` carries web/admin/API. Postgres and Redis publish no ports. Dev ports for web/admin/api
  bind to 127.0.0.1 only; the prod override removes all published ports (traffic arrives via
  Cloudflare Tunnel, CP-11).
- `docker compose up` from the root works via `compose.yaml` → `include: infra/docker-compose.yml`.
  Prod: `-f infra/docker-compose.yml -f infra/docker-compose.prod.yml`.
- The worker needs outbound access later (email/R2). It will get a separate egress network
  then, rather than loosening `backend`.
