#!/bin/sh
# Create .env from .env.example, filling every empty password, key and shared secret with a
# random 256-bit hex value.
# Refuses to overwrite an existing .env.
set -eu
cd "$(dirname "$0")/../.."
if [ -e .env ]; then
  echo ".env already exists; not overwriting." >&2
  exit 1
fi
umask 077
while IFS= read -r line; do
  case "$line" in
    *_PASSWORD=|*_ENCRYPTION_KEY=|*_ACCESS_KEY_ID=|*_SECRET_ACCESS_KEY=|*_SECRET=) printf '%s%s\n' "$line" "$(openssl rand -hex 32)" ;;
    *) printf '%s\n' "$line" ;;
  esac
done < .env.example > .env
echo "Created .env with generated secrets (mode 600)."
