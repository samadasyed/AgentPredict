# Shared by the scripts in ops/web/. Sourced, not run.
#
# Names can be overridden from the environment so the whole switch can be
# rehearsed on a throwaway network without touching the live containers.

repo="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
data="${AP_DATA_DIR:-$repo/data}"
image="${AP_WEB_IMAGE:-localhost/agentpredict-web}"
old="${AP_OLD:-ap-dash}"                 # the legacy site's container
new="${AP_NEW:-ap-web}"                  # the v2 site's container
net="${AP_NET:-agentpredict_net}"        # the network the tunnel is on
alias="${AP_ALIAS:-ap-dash}"             # the name the tunnel sends visitors to
# The rest of the legacy stack, in the order it has to start.
legacy="${AP_LEGACY-ap-engine ap-rag ap-gateway ap-pm ap-mma}"
tunnel="${AP_TUNNEL-ap-tunnel}"          # empty: do not check a tunnel
public_url="${AP_PUBLIC_URL-https://agentpredictmma.com}"   # empty: skip the outside check
local_port="${AP_LOCAL_PORT:-8610}"      # the live site on this machine only
FLAG="--yes-switch-production"

say() { echo "web: $*"; }
die() { echo "web: $*" >&2; exit 1; }

exists() { podman container exists "$1"; }
running() { [ "$(podman inspect --format '{{.State.Running}}' "$1" 2>/dev/null)" = "true" ]; }

# start_site NAME TAG [extra podman-run arguments...]
# Locked down: read-only root, no capabilities but binding port 80, no new
# privileges. The data directory is mounted writable only because SQLite in
# WAL mode needs to create its -shm file beside the database; the site itself
# opens the database read-only. SELinux labelling is off for this container
# rather than relabelling the whole data directory.
start_site() {
    local name="$1" tag="$2"; shift 2
    podman run -d --name "$name" \
        --read-only --tmpfs /tmp \
        --cap-drop=all --cap-add=NET_BIND_SERVICE \
        --security-opt no-new-privileges --security-opt label=disable \
        --pids-limit 256 \
        --log-driver k8s-file --log-opt max-size=10m \
        -v "$data:/data" \
        "$@" "$image:$tag" >/dev/null
}

# probe NETWORK URL: fetch URL from inside NETWORK and print the body.
probe() {
    podman run --rm --network "$1" --entrypoint python "$image:${tag:-candidate}" -c '
import sys, urllib.request
try:
    print(urllib.request.urlopen(sys.argv[1], timeout=5).read().decode("utf-8", "replace")[:2000])
except Exception as exc:
    print(f"probe failed: {exc}"); sys.exit(1)' "$2"
}

is_v2() { grep -q '"status": *"ok"' <<<"$1" && grep -q '"fights"' <<<"$1"; }

# wait_v2 COMMAND...: run COMMAND up to 30 times, two seconds apart, until it prints the
# v2 health answer.
wait_v2() {
    local body
    for _ in $(seq 30); do
        if body="$("$@" 2>/dev/null)" && is_v2 "$body"; then return 0; fi
        python3 -c 'import time; time.sleep(2)'
    done
    return 1
}
