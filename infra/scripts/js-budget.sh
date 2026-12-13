#!/bin/sh
# First-load JavaScript budget (ADR 0019): for each page, sum the gzip size (default level) of
# every <script src> the page loads in a modern browser. Scripts marked noModule are skipped:
# only browsers without ES module support download them. Each file is counted once per page.
#
# Usage: js-budget.sh BASE_URL BUDGET_KB PATH [PATH ...]
# Set JS_BUDGET_COOKIE (e.g. a guest session cookie) for pages that redirect without one, such
# as /checkout. Exits 1 if any page is over budget or cannot be measured.
set -eu
base=$1
budget_kb=$2
shift 2
budget=$((budget_kb * 1024))
status=0
for path in "$@"; do
  html=$(curl -fsS -b "${JS_BUDGET_COOKIE:-}" "$base$path") || { echo "FAIL $path: page did not load" >&2; status=1; continue; }
  srcs=$(printf '%s' "$html" | grep -oE '<script[^>]*>' | grep -viE 'nomodule' \
    | sed -nE 's/.*src="([^"]+)".*/\1/p' | sort -u)
  if [ -z "$srcs" ]; then
    echo "FAIL $path: no scripts found" >&2
    status=1
    continue
  fi
  total=0
  for src in $srcs; do
    case "$src" in
      /*) url="$base$src" ;;
      *) echo "FAIL $path: off-site script $src" >&2; status=1; continue ;;
    esac
    size=$(curl -fsS "$url" | gzip -c | wc -c)
    total=$((total + size))
  done
  kb=$(awk "BEGIN { printf \"%.1f\", $total / 1024 }")
  if [ "$total" -gt "$budget" ]; then
    echo "FAIL $path: $kb KB gzipped (budget $budget_kb KB)"
    status=1
  else
    echo "ok   $path: $kb KB gzipped (budget $budget_kb KB)"
  fi
done
exit $status
