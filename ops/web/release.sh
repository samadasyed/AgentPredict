#!/usr/bin/env bash
# After the switch: replace the running v2 site with a newly built image.
# A few seconds of downtime while the container is swapped. If the new image
# does not answer, the previous one is started again.
#
#   ops/web/build.sh && ops/web/release.sh --yes-switch-production
set -euo pipefail
. "$(dirname "$0")/lib.sh"
tag="${AP_WEB_TAG:-candidate}"

podman image exists "$image:$tag" || die "no image $image:$tag: run ops/web/build.sh first"
running "$new" || die "$new is not running: the first switch is ops/web/cutover.sh"
if [ "${1:-}" != "$FLAG" ]; then
    say "would replace $new with $image:$tag; nothing was changed. To do it: $0 $FLAG"
    exit 0
fi

serve() {   # serve TAG
    start_site "$new" "$1" --network "$net" --network-alias "$alias" --restart=always \
        -p "127.0.0.1:$local_port:80"
}

previous="$(podman inspect --format '{{.Image}}' "$new")"
podman tag "$previous" "$image:previous"
podman rm -f "$new" >/dev/null
if serve "$tag" && wait_v2 probe "$net" "http://$alias:80/healthz"; then
    podman tag "$image:$tag" "$image:live"
    say "$new now runs $image:$tag (the one before is tagged previous)"
else
    say "FAILED: the new image does not answer. Starting the previous one again"
    podman rm -f "$new" >/dev/null 2>&1 || true
    serve previous && wait_v2 probe "$net" "http://$alias:80/healthz" || die "the previous image does not answer either"
    die "the previous image is serving again; the release was not made"
fi
