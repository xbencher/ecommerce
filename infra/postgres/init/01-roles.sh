#!/bin/sh
# First-boot only (empty data dir). Least-privilege roles:
#   commerce_migrator — owns the schema; used only by Alembic migrations.
#   commerce_app      — DML only on tables the migrator creates; used by API and worker.
set -eu

psql --no-psqlrc -v ON_ERROR_STOP=1 \
  --username "$POSTGRES_USER" --dbname "$POSTGRES_DB" \
  -v db="$POSTGRES_DB" \
  -v migrator_password="$POSTGRES_MIGRATOR_PASSWORD" \
  -v app_password="$POSTGRES_APP_PASSWORD" <<'SQL'
CREATE ROLE commerce_migrator LOGIN PASSWORD :'migrator_password';
CREATE ROLE commerce_app LOGIN PASSWORD :'app_password' CONNECTION LIMIT 200;

REVOKE ALL ON DATABASE :"db" FROM PUBLIC;
GRANT CONNECT, TEMPORARY ON DATABASE :"db" TO commerce_migrator;
GRANT CONNECT ON DATABASE :"db" TO commerce_app;

REVOKE ALL ON SCHEMA public FROM PUBLIC;
ALTER SCHEMA public OWNER TO commerce_migrator;
-- Extensions need a superuser, so they are created here (the migrator only checks for them)
-- in their own schema: `public` holds only what migrations create. Always used qualified.
CREATE SCHEMA IF NOT EXISTS extensions;
REVOKE ALL ON SCHEMA extensions FROM PUBLIC;
GRANT USAGE ON SCHEMA extensions TO commerce_migrator, commerce_app;
CREATE EXTENSION IF NOT EXISTS pg_trgm SCHEMA extensions;  -- trigram search (migration 0004)
GRANT USAGE ON SCHEMA public TO commerce_app;

ALTER DEFAULT PRIVILEGES FOR ROLE commerce_migrator IN SCHEMA public
  GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO commerce_app;
ALTER DEFAULT PRIVILEGES FOR ROLE commerce_migrator IN SCHEMA public
  GRANT USAGE, SELECT ON SEQUENCES TO commerce_app;
ALTER DEFAULT PRIVILEGES FOR ROLE commerce_migrator IN SCHEMA public
  GRANT EXECUTE ON FUNCTIONS TO commerce_app;

ALTER ROLE commerce_app SET statement_timeout = '15s';
ALTER ROLE commerce_app SET idle_in_transaction_session_timeout = '30s';
SQL
