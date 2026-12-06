#!/usr/bin/env bash
# One unattended pass over the platform's data:
#   check the ledger -> sync schedule and results -> add statistics for recent
#   cards -> archive market prices -> rebuild ratings -> issue forecasts and
#   append a checkpoint -> write the notes that are due -> store report cards
#   for finished cards -> daily backup.
#
# Safe to run by hand at any time; a second copy exits at once. Exit status is
# 0 when every step worked, 1 when a sync or the forecast step failed (the
# later steps still run), 2 when the ledger failed its check (nothing runs).
set -u

repo="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
ap="$repo/.venv/bin/ap"
data="${AP_DATA_DIR:-$repo/data}"
checkpoints="${AP_CHECKPOINTS:-$repo/ledger/checkpoints.jsonl}"
schedule_max_age="${AP_SCHEDULE_MAX_AGE_MINUTES:-360}"
keep="${AP_BACKUPS_KEPT:-14}"

mkdir -p "$data"
exec 9>"$data/refresh.lock"
if ! flock -n 9; then
    echo "refresh: another pass is running; nothing to do"
    exit 0
fi

step() {  # step <name> <command...>: run quietly, report one line, remember failure
    local name="$1" out
    shift
    if out="$("$@" 2>&1)"; then
        echo "refresh: $name ok"
    else
        echo "refresh: $name FAILED"
        echo "$out" | tail -n 20
        status=1
    fi
}

# Never append to a ledger that fails its own check or a published head.
if ! "$ap" verify-ledger --checkpoints "$checkpoints" >/dev/null; then
    echo "refresh: ledger check FAILED; stopping before anything is written"
    exit 2
fi

status=0
step "schedule" "$ap" sync-schedule --max-age-minutes "$schedule_max_age"
step "statistics" "$ap" sync-stats
step "markets" "$ap" sync-markets
step "price history" "$ap" sync-prices
step "ratings" "$ap" rate

if forecast="$("$ap" forecast --checkpoint "$checkpoints" 2>&1)"; then
    echo "refresh: forecast ok $(echo "$forecast" | tr -d '\n ' | cut -c1-240)"
else
    echo "refresh: forecast FAILED"
    echo "$forecast" | tail -n 20
    status=1
fi

# After the forecasts, so a note is written from the numbers just frozen. The
# language model runs on this machine; when it cannot be used a template is
# stored instead, so this step fails only if our own code does.
step "analysis" "$ap" analyze

step "report cards" "$ap" grade

# One verified snapshot per UTC day.
today="$(date -u +%Y%m%d)"
if ! compgen -G "$data/backups/agentpredict-${today}T*.sqlite" >/dev/null; then
    step "backup" "$ap" backup --dir "$data/backups" --keep "$keep"
fi

exit "$status"
