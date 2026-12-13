#!/bin/sh
# Alert heartbeat (ADR 0021). The API is never reachable from the internet, so an outside
# monitor cannot poll /health/alerts. Instead the host runs this every minute: it asks the API
# on the internal network, and pings the monitor's heartbeat URL only when nothing is firing.
# The monitor pages when a ping is missed, which also covers the host, Docker or the API
# being down. See docs/runbooks/production-deploy.md, "Alerts".
#
#   HEARTBEAT_URL=https://... sh infra/scripts/alert-heartbeat.sh
#
# HEARTBEAT_URL is a credential (anyone holding it can fake a healthy store): keep it in the
# root-only host env file. ALERTS_TOKEN must be set for the API. COMPOSE overrides the
# compose command (production: the two -f files and --env-file).
set -eu

: "${HEARTBEAT_URL:?set HEARTBEAT_URL to the heartbeat URL of the monitor}"
compose=${COMPOSE:-docker compose}

# Runs inside the API container, which holds ALERTS_TOKEN; the token never reaches this shell.
check='
import json, os, sys, urllib.error, urllib.request
token = os.environ.get("ALERTS_TOKEN")
if not token:
    sys.exit("ALERTS_TOKEN is not set for the API")
request = urllib.request.Request(
    "http://127.0.0.1:8000/health/alerts", headers={"Authorization": f"Bearer {token}"}
)
try:
    with urllib.request.urlopen(request, timeout=10) as response:
        body = json.load(response)
except urllib.error.HTTPError as error:
    detail = error.read(500).decode(errors="replace")
    sys.exit(f"alerts endpoint answered {error.code}: {detail}")
except OSError as error:
    sys.exit(f"alerts endpoint unreachable: {error}")
if body.get("status") != "ok":
    sys.exit(f"alerting: {body}")
'

if $compose exec -T api python -c "$check"; then
  # The URL goes to curl on stdin, not the command line, so it never shows in `ps`.
  printf 'url = "%s"\n' "$HEARTBEAT_URL" | curl -fsS -m 10 --retry 2 -o /dev/null -K -
else
  echo "alert heartbeat withheld" >&2
  exit 1
fi
