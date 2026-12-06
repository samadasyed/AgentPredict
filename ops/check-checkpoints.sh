#!/usr/bin/env bash
# check-checkpoints.sh <base-commit>
# Fails if ledger/checkpoints.jsonl at <base-commit> is not a prefix of the
# current file: published ledger heads may be added to, never edited or removed.
set -eu
base="${1:-}"
file="ledger/checkpoints.jsonl"
cd "$(git rev-parse --show-toplevel)"

if [ -z "$base" ] || ! git cat-file -e "$base^{commit}" 2>/dev/null; then
    echo "checkpoints: no base commit to compare with; skipped"
    exit 0
fi
if ! git cat-file -e "$base:$file" 2>/dev/null; then
    echo "checkpoints: $file did not exist at $base; nothing to compare"
    exit 0
fi
if [ ! -f "$file" ]; then
    echo "checkpoints: $file existed at $base and has been removed" >&2
    exit 1
fi

old="$(mktemp)"
trap 'rm -f "$old"' EXIT
git show "$base:$file" > "$old"
bytes="$(wc -c < "$old")"
if ! cmp -s -n "$bytes" "$old" "$file"; then
    echo "checkpoints: lines published at $base were changed or removed" >&2
    exit 1
fi
echo "checkpoints: $(wc -l < "$old") published line(s) intact, $(($(wc -l < "$file") - $(wc -l < "$old"))) added"
