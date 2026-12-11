#!/bin/sh
# Writes the ACL file to tmpfs from REDIS_PASSWORD (stored as a SHA-256 hash, never on disk
# in plaintext), disables the passwordless `default` user and starts Redis.
set -eu
: "${REDIS_PASSWORD:?REDIS_PASSWORD is required}"

hash=$(printf '%s' "$REDIS_PASSWORD" | sha256sum | cut -d' ' -f1)
umask 077
cat > /tmp/users.acl <<ACL
user default off
user app on #${hash} ~* &* +@all -@admin -@dangerous +info
ACL
unset REDIS_PASSWORD hash

exec redis-server \
  --aclfile /tmp/users.acl \
  --protected-mode yes \
  --appendonly yes \
  --dir /data \
  --maxmemory-policy noeviction
