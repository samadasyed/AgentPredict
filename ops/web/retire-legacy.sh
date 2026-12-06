#!/usr/bin/env bash
# Stop the legacy containers that nothing reaches any more now that the v2 site
# is live. They are stopped and kept, with their restart policy set to no, so
# ops/web/rollback.sh can still start the whole legacy stack again.
#
#   ops/web/retire-legacy.sh --yes-switch-production
set -euo pipefail
. "$(dirname "$0")/lib.sh"
tag=live

running "$new" || die "$new is not running: the legacy stack is not retired while v2 is down"
if [ "${1:-}" != "$FLAG" ]; then
    say "would stop (and keep) $legacy; nothing was changed. To do it: $0 $FLAG"
    exit 0
fi
wait_v2 probe "$net" "http://$alias:80/healthz" || die "\"$alias\" does not answer as the v2 site; nothing was changed"
for name in $legacy; do
    exists "$name" || { say "$name does not exist, skipped"; continue; }
    podman update --restart=no "$name" >/dev/null
    running "$name" && podman stop "$name" >/dev/null
    say "stopped $name (kept)"
done
