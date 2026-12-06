#!/usr/bin/env bash
# Undo ops/web/cutover.sh: remove the v2 site's container and start the legacy
# dashboard again, with the rest of the legacy stack if it was retired. The v2 image, the database and the timers are left alone.
#
#   ops/web/rollback.sh --yes-switch-production
set -euo pipefail
. "$(dirname "$0")/lib.sh"

exists "$old" || die "the legacy container $old no longer exists: it cannot be started again"
if [ "${1:-}" != "$FLAG" ]; then
    say "would remove $new and start $old again; nothing was changed. To do it: $0 $FLAG"
    exit 0
fi
podman rm -f "$new" >/dev/null 2>&1 || true
for name in $legacy; do          # stopped by retire-legacy.sh: the dashboard needs them
    if exists "$name" && ! running "$name"; then
        podman update --restart=always "$name" >/dev/null
        podman start "$name" >/dev/null
        say "started $name again"
    fi
done
podman update --restart=always "$old" >/dev/null
podman start "$old" >/dev/null
running "$old" || die "$old did not start: podman logs $old"
say "$old is running again and $new is gone"
