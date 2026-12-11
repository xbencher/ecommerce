# 0005 — Postgres roles and Redis ACL

**Postgres** (`infra/postgres/init/01-roles.sh`, first boot only):

- `POSTGRES_SUPERUSER`: maintenance only, never used by apps.
- `commerce_migrator`: owns schema `public`; used only by Alembic (CP-2).
- `commerce_app`: `CONNECT` + `USAGE`, and DML on migrator-created objects via default
  privileges. Cannot create/drop/alter (verified). `statement_timeout 15s`,
  `idle_in_transaction_session_timeout 30s`. `PUBLIC` privileges revoked.
- The append-only audit log (CP-3) will grant `commerce_app` only `INSERT, SELECT` on it.

**Redis** (`infra/redis/entrypoint.sh`): ACL file generated in tmpfs with a SHA-256 password hash;
`default` user disabled; `app` user is `+@all -@admin -@dangerous +info`. `INFO` is granted
because arq calls it at startup. FLUSHALL/CONFIG/KEYS/DEBUG are denied (verified). AOF on,
`noeviction` so queued jobs are never silently dropped.
