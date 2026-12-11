# 0001 — Toolchain versions

**Context.** The brief asks for "latest stable" everywhere. Several newest majors are not yet
supported by tools the brief also requires.

**Decision.**

- **TypeScript 5.9.3**, not 7.x: `typescript-eslint` (strict-type-checked) supports `<6.1`, and
  `openapi-typescript` requires `^5`.
- **ESLint 9.39**, not 10: `eslint-plugin-react` and `eslint-plugin-jsx-a11y` declare ESLint ≤ 9.
  pnpm reports ESLint 9 as deprecated; revisit when both plugins support 10.
- **redis-py 5.3** (client), Redis **8** (server): `arq` requires `redis<6`. RESP is compatible.
- **uvicorn multi-process workers** (`WEB_CONCURRENCY`) instead of gunicorn: one fewer
  dependency; uvicorn supervises workers natively.
- **Node 22 LTS** on host and in images; Next.js 16, React 19.3, Zod 4, Tailwind 4 (CP-1).
- **Python 3.12**, Postgres **18**, Redis **8**, pnpm **10**, uv **0.13**.
- Starlette's test client uses **httpx2** (the `httpx` path is deprecated).

**Consequences.** Re-evaluate TS 7 / ESLint 10 / redis-py 8 each checkpoint; upgrading is a
lockfile change plus a full CI run.
