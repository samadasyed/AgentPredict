#!/usr/bin/env bash
# Run the candidate image on this machine only, beside whatever is live:
#   ops/web/preview.sh start   ->  http://127.0.0.1:8611
#   ops/web/preview.sh stop
# It reads the same database as the live site and is not reachable from outside.
set -euo pipefail
. "$(dirname "$0")/lib.sh"
name="apv2-preview"; port="${AP_PREVIEW_PORT:-8611}"

case "${1:-}" in
start)
    podman rm -f "$name" >/dev/null 2>&1 || true
    start_site "$name" candidate -p "127.0.0.1:$port:80"
    wait_v2 curl -fsS "http://127.0.0.1:$port/healthz" || die "the preview did not come up: podman logs $name"
    say "preview of $image:candidate at http://127.0.0.1:$port"
    ;;
stop) podman rm -f "$name" >/dev/null 2>&1 || true; say "preview stopped" ;;
*) die "usage: preview.sh start|stop" ;;
esac
