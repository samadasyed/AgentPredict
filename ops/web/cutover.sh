#!/usr/bin/env bash
# Put the v2 site on the public address in place of the legacy dashboard.
#
# The Cloudflare tunnel sends visitors to the name "ap-dash" on the container
# network. This stops the legacy container of that name (it is kept, not
# removed) and starts the v2 site answering to the same name, so nothing
# changes at Cloudflare. If the v2 site does not answer afterwards, the legacy
# container is started again automatically.
#
#   ops/web/cutover.sh                           say what would happen, change nothing
#   ops/web/cutover.sh --yes-switch-production   do it (the owner's approval is required)
#
# Back out at any time with ops/web/rollback.sh. The other legacy containers
# keep running; nothing reaches them once the dashboard is stopped.
set -euo pipefail
. "$(dirname "$0")/lib.sh"
tag="${AP_WEB_TAG:-candidate}"

podman image exists "$image:$tag" || die "no image $image:$tag: run ops/web/build.sh first"
exists "$old" || die "the legacy container $old does not exist"
running "$old" || die "$old is not running: has the switch already been made? (see rollback.sh)"
exists "$new" && die "a container named $new already exists: use ops/web/release.sh to update it"
[ -z "$tunnel" ] || running "$tunnel" || die "the tunnel container $tunnel is not running"
[ -f "$data/agentpredict.sqlite" ] || die "no database at $data/agentpredict.sqlite"

if [ "${1:-}" != "$FLAG" ]; then
    say "would stop $old (kept, restart policy set to no) and start $new from $image:$tag"
    say "answering to \"$alias\" on $net; nothing was changed. To switch: $0 $FLAG"
    exit 0
fi

say "checking the image before touching anything"
smoke="apv2-smoke-$$"
start_site "$smoke" "$tag" --network "$net"
if ! wait_v2 probe "$net" "http://$smoke:80/healthz"; then
    podman logs "$smoke" 2>&1 | tail -n 20; podman rm -f "$smoke" >/dev/null
    die "the image does not serve the site on $net; nothing was changed"
fi
podman rm -f "$smoke" >/dev/null

back_out() {
    say "FAILED: $1. Putting the legacy site back"
    podman rm -f "$new" >/dev/null 2>&1 || true
    podman update --restart=always "$old" >/dev/null
    podman start "$old" >/dev/null
    die "the legacy site is running again; the switch was not made"
}

say "stopping $old and starting $new"
podman update --restart=no "$old" >/dev/null     # or a reboot would start both
podman stop "$old" >/dev/null
start_site "$new" "$tag" --network "$net" --network-alias "$alias" --restart=always \
    -p "127.0.0.1:$local_port:80" || back_out "$new did not start"

wait_v2 probe "$net" "http://$alias:80/healthz" || back_out "\"$alias\" does not answer as the v2 site on $net"
say "\"$alias\" on $net is the v2 site"

if [ -n "$public_url" ]; then
    wait_v2 curl -fsS -m 10 "$public_url/healthz" || back_out "$public_url/healthz does not answer as the v2 site"
    say "$public_url is the v2 site"
fi
podman tag "$image:$tag" "$image:live"
say "done. To go back: ops/web/rollback.sh $FLAG"
