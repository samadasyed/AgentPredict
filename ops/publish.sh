#!/usr/bin/env bash
# Publish what this machine produces on its own. New lines in
# ledger/checkpoints.jsonl are committed (that file alone) and the work branch
# is pushed. With --merge the work branch is then merged into the main branch
# through a pull request once CI passes, but only when the checkpoint file is
# the only thing that differs between the two: code never reaches the main
# branch this way. Nothing is ever forced.
#
#   ops/publish.sh [--merge] [--dry-run]
#
# Exit status: 0 done or nothing to do, 1 a step failed (the next run tries
# again), 3 the working copy is not in a state to commit from (another branch
# checked out, or a merge or rebase under way).
set -euo pipefail

root="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$root"
file="ledger/checkpoints.jsonl"
remote="${AP_PUBLISH_REMOTE:-origin}"
branch="${AP_PUBLISH_BRANCH:-samad}"
base="${AP_PUBLISH_BASE:-main}"
wait_s="${AP_PUBLISH_WAIT:-300}"

merge=0
dry=0
for arg in "$@"; do
    case "$arg" in
        --merge) merge=1 ;;
        --dry-run) dry=1 ;;
        *) echo "usage: $0 [--merge] [--dry-run]" >&2; exit 64 ;;
    esac
done

say() { echo "publish: $*"; }
fail() { echo "publish: $*" >&2; exit 1; }
skip() { echo "publish: $*; nothing was changed" >&2; exit 3; }
through() { tail -n 1 | sed -n 's/.*"created_at": *"\([^"]*\)".*/\1/p'; }

lockdir="${AP_DATA_DIR:-$root/data}"
mkdir -p "$lockdir"
exec 8>"$lockdir/publish.lock"
if ! flock -n 8; then
    say "another run is in progress"
    exit 0
fi

# --- is the working copy in a state to commit from? ------------------------
if [ "$(git symbolic-ref --short -q HEAD || true)" != "$branch" ]; then
    skip "the working copy is not on $branch"
fi
gitdir="$(git rev-parse --git-dir)"
for marker in MERGE_HEAD CHERRY_PICK_HEAD REVERT_HEAD rebase-merge rebase-apply; do
    if [ -e "$gitdir/$marker" ]; then
        skip "a merge or rebase is under way"
    fi
done

# --- commit new checkpoint lines, and only those ---------------------------
if ! git diff --quiet HEAD -- "$file"; then
    if [ "$(tail -c 1 "$file" | od -An -c | tr -d ' ')" != '\n' ]; then
        fail "the last line of $file is not finished; the next run tries again"
    fi
    if grep -qv '^{.*}$' "$file"; then
        fail "$file has a line that is not one JSON object; not committing"
    fi
    if ! ops/check-checkpoints.sh HEAD >/dev/null; then
        fail "lines of $file that are already committed were changed; not committing"
    fi
    added="$(($(wc -l < "$file") - $(git show "HEAD:$file" | wc -l)))"
    upto="$(through < "$file")"
    if [ "$dry" = 1 ]; then
        say "would commit $added new checkpoint line(s), through ${upto:-the latest pass}"
    else
        git commit -q -m "chore(ledger): checkpoints through ${upto:-the latest pass}" -- "$file"
        say "committed $added new checkpoint line(s), through ${upto:-the latest pass}"
    fi
fi

# --- push the work branch ---------------------------------------------------
git fetch -q "$remote" "$branch" || fail "could not reach $remote"
if [ "$(git rev-list --count "$branch..$remote/$branch")" != 0 ]; then
    fail "$remote/$branch has commits this copy does not have; they must be brought in by hand"
fi
ahead="$(git rev-list --count "$remote/$branch..$branch")"
if [ "$ahead" != 0 ]; then
    if [ "$dry" = 1 ]; then
        say "would push $ahead commit(s) to $remote/$branch"
    else
        git push -q "$remote" "$branch" || fail "push to $remote/$branch failed"
        say "pushed $ahead commit(s) to $remote/$branch"
    fi
fi

# --- merge into the main branch, checkpoints only ---------------------------
[ "$merge" = 1 ] || exit 0
git fetch -q "$remote" "$base" || fail "could not reach $remote"
head="$(git rev-parse "$remote/$branch")"
changed="$(git diff --name-only "$remote/$base" "$head")"
if [ -z "$changed" ]; then
    say "$base already has everything on $branch"
    exit 0
fi
if [ "$changed" != "$file" ]; then
    say "$branch differs from $base in more than the checkpoints; left for a pull request made by hand"
    exit 0
fi
command -v gh >/dev/null || fail "gh is not installed; cannot open a pull request"
if [ "$dry" = 1 ]; then
    say "would merge the checkpoints into $base through a pull request"
    exit 0
fi

open_pr() { gh pr list --head "$branch" --base "$base" --state open --json number -q '.[0].number // empty'; }
pr="$(open_pr)" || fail "could not list pull requests"
if [ -z "$pr" ]; then
    upto="$(git show "$head:$file" | through)"
    gh pr create --base "$base" --head "$branch" \
        --title "Ledger checkpoints through ${upto:-the latest pass}" \
        --body "New lines in \`$file\`, published by the machine that runs the hourly pass. No other file differs from \`$base\`." \
        >/dev/null || fail "could not open a pull request"
    pr="$(open_pr)"
    [ -n "$pr" ] || fail "the pull request was opened but cannot be found"
fi

deadline="$(($(date +%s) + wait_s))"
while :; do
    if [ "$(gh pr view "$pr" --json headRefOid -q .headRefOid 2>/dev/null || true)" = "$head" ]; then
        checks="$(gh pr checks "$pr" --json bucket -q '.[].bucket' 2>/dev/null || true)"
        case "$checks" in
            *fail*|*cancel*) fail "CI failed on pull request #$pr; not merged" ;;
        esac
        if [ -n "$checks" ] && ! grep -qv -e '^pass$' -e '^skipping$' <<<"$checks"; then
            break
        fi
    fi
    if [ "$(date +%s)" -ge "$deadline" ]; then
        fail "CI had not finished on pull request #$pr after ${wait_s}s; the next run merges it"
    fi
    sleep "${AP_PUBLISH_POLL:-15}"
done
gh pr merge "$pr" --merge --match-head-commit "$head" >/dev/null || fail "could not merge pull request #$pr"
say "merged pull request #$pr into $base"
