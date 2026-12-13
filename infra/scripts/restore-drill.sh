#!/bin/sh
# Backup/restore drill (ADR 0021): proves a backup restores, without touching the live store.
#
#   sh infra/scripts/restore-drill.sh [backup-folder]
#
# With no folder it takes a fresh backup first (infra/scripts/backup.sh). Then it:
#   1. checks the backup's SHA-256 sums;
#   2. starts a throwaway Postgres (same pinned image, same role script, memory-only storage,
#      no network), restores the dump into it and compares every table, row count and content
#      checksum, with the live database;
#   3. starts a throwaway SeaweedFS (same pinned image, memory-only) on the media network,
#      imports the bucket archive into it through the API's own client, exports it again and
#      compares every object byte for byte;
#   4. removes both throwaway containers, pass or fail.
# Exit status 0 means the backup is good. COMPOSE overrides the compose command.
set -eu

compose=${COMPOSE:-docker compose}
here=$(cd "$(dirname "$0")" && pwd)
root=$(cd "$here/../.." && pwd)
project=${COMPOSE_PROJECT_NAME:-luxury-ecommerce}
pg=drill-postgres-$$
media=drill-media-$$
work=$(mktemp -d)
cleanup() {
  docker rm -f "$pg" "$media" > /dev/null 2>&1 || true
  rm -rf "$work"
}
trap cleanup EXIT INT TERM

step() { printf '\n== %s\n' "$1"; }
image_of() { docker inspect --format '{{.Config.Image}}' "$($compose ps -q "$1")"; }

if [ $# -gt 0 ]; then backup=$1; else backup=$(sh "$here/backup.sh" "$work/backups"); fi

step "1. checksums ($backup)"
if command -v sha256sum > /dev/null; then sum="sha256sum"; else sum="shasum -a 256"; fi
(cd "$backup" && $sum -c SHA256SUMS)

step "2. database"
database=$($compose exec -T postgres sh -c 'printf %s "$POSTGRES_DB"')
# The same superuser name as the live cluster: the dump names it as the owner of what it made.
superuser=$($compose exec -T postgres sh -c 'printf %s "$POSTGRES_USER"')
secret() { od -An -N24 -tx1 /dev/urandom | tr -d ' \n'; }
POSTGRES_PASSWORD=$(secret) POSTGRES_MIGRATOR_PASSWORD=$(secret) POSTGRES_APP_PASSWORD=$(secret) \
  docker run -d --name "$pg" --network none \
  -e POSTGRES_USER="$superuser" -e POSTGRES_DB="$database" \
  -e POSTGRES_PASSWORD -e POSTGRES_MIGRATOR_PASSWORD -e POSTGRES_APP_PASSWORD \
  -v "$root/infra/postgres/init:/docker-entrypoint-initdb.d:ro" \
  --tmpfs /var/lib/postgresql:rw,size=2g --tmpfs /var/run/postgresql \
  "$(image_of postgres)" > /dev/null
i=0
# The image restarts the server once after running the init scripts; wait for the final one.
until docker exec "$pg" pg_isready -q -U "$superuser" -d "$database" -h 127.0.0.1 2> /dev/null; do
  i=$((i + 1)); [ "$i" -lt 60 ] || { echo "drill postgres did not start" >&2; exit 1; }
  sleep 1
done
docker exec -i "$pg" pg_restore --exit-on-error --clean --if-exists -U "$superuser" -d "$database" \
  < "$backup/database.dump"

# One line per table: name, row count, and an md5 over its rows in a fixed order.
cat > "$work/fingerprint.sql" <<'SQL'
SELECT format(
  'SELECT %L || '' '' || count(*) || '' '' || coalesce(md5(string_agg(t::text, '','' ORDER BY t::text)), ''-'') FROM %I.%I t',
  table_name, table_schema, table_name)
FROM information_schema.tables
WHERE table_schema = 'public' AND table_type = 'BASE TABLE'
ORDER BY table_name \gexec
SQL
docker exec -i "$pg" psql -X -qAt -v ON_ERROR_STOP=1 -U "$superuser" -d "$database" < "$work/fingerprint.sql" \
  > "$work/restored.txt"
$compose exec -T postgres sh -c 'psql -X -qAt -v ON_ERROR_STOP=1 -U "$POSTGRES_USER" -d "$POSTGRES_DB"' \
  < "$work/fingerprint.sql" > "$work/live.txt"
tables=$(wc -l < "$work/restored.txt" | tr -d ' ')
[ "$tables" -gt 0 ] || { echo "no tables were compared" >&2; exit 1; }
if ! diff -u "$work/live.txt" "$work/restored.txt"; then
  echo "restored database differs from the live one (writes since the backup show here too)" >&2
  exit 1
fi
echo "database: $tables tables match the live store (rows and contents)"
docker exec "$pg" psql -X -qAt -U "$superuser" -d "$database" -c 'SELECT version_num FROM alembic_version'

step "3. buckets"
S3_ACCESS_KEY_ID=$($compose exec -T api printenv S3_ACCESS_KEY_ID)
S3_SECRET_ACCESS_KEY=$($compose exec -T api printenv S3_SECRET_ACCESS_KEY)
MEDIA_BUCKET=$($compose exec -T api printenv MEDIA_BUCKET)
UPLOADS_BUCKET=$($compose exec -T api printenv UPLOADS_BUCKET)
export S3_ACCESS_KEY_ID S3_SECRET_ACCESS_KEY MEDIA_BUCKET UPLOADS_BUCKET
docker run -d --name "$media" --network "${project}_media" --user 1000:1000 \
  -e S3_ACCESS_KEY_ID -e S3_SECRET_ACCESS_KEY -e MEDIA_BUCKET -e UPLOADS_BUCKET \
  -e MEDIA_HOST="$media" \
  -v "$root/infra/seaweedfs/entrypoint.sh:/etc/seaweedfs/entrypoint.sh:ro" \
  --tmpfs /data:rw,uid=1000,gid=1000,size=2g --tmpfs /tmp:uid=1000,gid=1000,mode=0700 \
  --entrypoint /bin/sh "$(image_of media)" /etc/seaweedfs/entrypoint.sh > /dev/null
i=0
until docker exec "$media" wget -q -O /dev/null http://127.0.0.1:8333/healthz 2> /dev/null; do
  i=$((i + 1)); [ "$i" -lt 60 ] || { echo "drill media store did not start" >&2; exit 1; }
  sleep 1
done
# The gateway answers health checks before its buckets are ready; give it a moment.
sleep 3
drill_endpoint="http://$media:8333"
$compose exec -T -e S3_ENDPOINT_URL="$drill_endpoint" api \
  python -m commerce_api.bucket_archive import < "$backup/buckets.tar"
$compose exec -T -e S3_ENDPOINT_URL="$drill_endpoint" api \
  python -m commerce_api.bucket_archive export > "$work/round-trip.tar"
mkdir "$work/before" "$work/after"
tar -xf "$backup/buckets.tar" -C "$work/before"
tar -xf "$work/round-trip.tar" -C "$work/after"
if ! diff -r "$work/before" "$work/after"; then
  echo "restored buckets differ from the backup" >&2
  exit 1
fi
objects=$(find "$work/after" -type f | wc -l | tr -d ' ')
expected=$(tar -tf "$backup/buckets.tar" | grep -vc '/$' || true)
[ "$objects" -eq "$expected" ] || { echo "expected $expected objects, found $objects" >&2; exit 1; }
echo "buckets: $objects objects restored byte for byte"

step "drill passed"
