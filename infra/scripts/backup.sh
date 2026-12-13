#!/bin/sh
# Back up the store: the database (pg_dump, custom format) and both buckets (tar stream),
# with SHA-256 checksums. Writes into a new folder under $1 (default ./backups) and prints its
# path. See docs/runbooks/backup-restore.md.
#
#   sh infra/scripts/backup.sh [parent-folder]
#
# The folder holds customer personal data: it is created private (umask 077) and must be
# encrypted before it leaves this machine. COMPOSE overrides the compose command.
set -eu

umask 077
compose=${COMPOSE:-docker compose}
parent=${1:-backups}
stamp=$(date -u +%Y%m%dT%H%M%SZ)
out="$parent/$stamp"
mkdir -p "$out"

# pg_dump takes a consistent snapshot while the store stays open.
$compose exec -T postgres sh -c \
  'pg_dump --no-password -U "$POSTGRES_USER" -d "$POSTGRES_DB" --format=custom --compress=zstd:6' \
  > "$out/database.dump"
$compose exec -T postgres sh -c 'pg_dump --version' > "$out/pg_dump.version"

# Objects are written under new keys and never changed, so an archive taken just after the
# dump holds every object the dump refers to (plus, at most, a few newer ones). Only the
# nightly storage sweep (03:41 UTC) deletes objects: do not schedule backups across it.
$compose exec -T api python -m commerce_api.bucket_archive export > "$out/buckets.tar"

if command -v sha256sum > /dev/null; then sum="sha256sum"; else sum="shasum -a 256"; fi
(cd "$out" && $sum database.dump buckets.tar > SHA256SUMS)
echo "$out"
