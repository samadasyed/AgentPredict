#!/usr/bin/env bash
# Build the v2 site image from the working tree and tag it "candidate".
# Touches nothing that is running.
set -euo pipefail
. "$(dirname "$0")/lib.sh"

rev="$(git -C "$repo" rev-parse --short HEAD)"
[ -z "$(git -C "$repo" status --porcelain -- src pyproject.toml uv.lock)" ] || rev="$rev-dirty"
podman build -q -f "$repo/ops/web/Containerfile" --ignorefile "$repo/ops/web/containerignore" \
    -t "$image:$rev" -t "$image:candidate" "$repo" >/dev/null
say "built $image:$rev (also tagged candidate)"
