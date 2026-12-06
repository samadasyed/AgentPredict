#!/usr/bin/env bash
# Between the hourly passes: read market price series every ten minutes, but
# only from the day before a card to the day after it. On every other day this
# exits without a request. Skipped when a full pass is running.
set -u

repo="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
data="${AP_DATA_DIR:-$repo/data}"

mkdir -p "$data"
exec 9>"$data/refresh.lock"
if ! flock -n 9; then
    echo "prices: a full pass is running; nothing to do"
    exit 0
fi
if out="$("$repo/.venv/bin/ap" sync-prices --near-card-only 2>&1)"; then
    echo "prices: ok $(echo "$out" | tr -d '\n ')"
else
    echo "prices: FAILED"
    echo "$out" | tail -n 20
    exit 1
fi
