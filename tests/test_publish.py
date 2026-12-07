"""ops/publish.sh against a throwaway repository, a local bare remote and a stand-in gh."""

import os
import shutil
import subprocess
from pathlib import Path

import pytest

OPS = Path(__file__).resolve().parents[1] / "ops"
FILE = "ledger/checkpoints.jsonl"

GH = """#!/usr/bin/env bash
echo "$*" >> "$GH_LOG"
case "$1 $2" in
    "pr list") cat "$GH_STATE" 2>/dev/null || true ;;
    "pr create") echo 7 > "$GH_STATE" ;;
    "pr view") git --git-dir="$GH_REMOTE" rev-parse samad ;;
    "pr checks") echo "${GH_CHECKS-pass}" ;;
    "pr merge") ;;
esac
"""


def git(cwd: Path, *args: str) -> str:
    done = subprocess.run(["git", *args], cwd=cwd, check=True, capture_output=True, text=True)
    return done.stdout.rstrip("\n")


def line(n: int) -> str:
    return f'{{"created_at": "2026-01-0{n}T00:00:00Z", "entries": {n}, "entry_hash": "{n:064d}"}}\n'


@pytest.fixture
def work(tmp_path, monkeypatch):
    for key in ("GIT_AUTHOR", "GIT_COMMITTER"):
        monkeypatch.setenv(f"{key}_NAME", "tester")
        monkeypatch.setenv(f"{key}_EMAIL", "tester@example.invalid")
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", os.devnull)
    monkeypatch.setenv("GIT_CONFIG_SYSTEM", os.devnull)
    remote = tmp_path / "remote.git"
    work = tmp_path / "work"
    git(tmp_path, "init", "-q", "--bare", "-b", "main", str(remote))
    git(tmp_path, "init", "-q", "-b", "main", str(work))
    (work / "ops").mkdir()
    for name in ("publish.sh", "check-checkpoints.sh"):
        shutil.copy2(OPS / name, work / "ops" / name)
    (work / "ledger").mkdir()
    (work / FILE).write_text(line(1))
    (work / "notes.txt").write_text("one\n")
    git(work, "add", "-A")
    git(work, "commit", "-q", "-m", "start")
    git(work, "remote", "add", "origin", str(remote))
    git(work, "push", "-q", "origin", "main")
    git(work, "checkout", "-q", "-b", "samad")
    git(work, "push", "-q", "origin", "samad")

    fake = tmp_path / "bin"
    fake.mkdir()
    (fake / "gh").write_text(GH)
    (fake / "gh").chmod(0o755)
    monkeypatch.setenv("PATH", f"{fake}{os.pathsep}{os.environ['PATH']}")
    monkeypatch.setenv("GH_LOG", str(tmp_path / "gh.log"))
    monkeypatch.setenv("GH_STATE", str(tmp_path / "gh.pr"))
    monkeypatch.setenv("GH_REMOTE", str(remote))
    monkeypatch.setenv("AP_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("AP_PUBLISH_WAIT", "0")
    return work


def publish(work: Path, *args: str) -> subprocess.CompletedProcess:
    return subprocess.run([str(work / "ops" / "publish.sh"), *args], cwd=work, capture_output=True, text=True)


def gh_calls(work: Path) -> str:
    log = work.parent / "gh.log"
    return log.read_text() if log.exists() else ""


def add_line(work: Path, n: int = 2) -> None:
    with (work / FILE).open("a") as handle:
        handle.write(line(n))


def test_commits_the_checkpoints_alone_and_pushes(work):
    add_line(work)
    (work / "notes.txt").write_text("edited, not committed\n")
    (work / "staged.txt").write_text("staged by a session\n")
    git(work, "add", "staged.txt")

    done = publish(work)

    assert done.returncode == 0, done.stderr
    assert git(work, "show", "--name-only", "--format=%s", "HEAD").split("\n") == [
        "chore(ledger): checkpoints through 2026-01-02T00:00:00Z", "", FILE]
    assert git(work, "rev-parse", "origin/samad") == git(work, "rev-parse", "HEAD")
    assert git(work, "ls-remote", "origin", "refs/heads/samad").split()[0] == git(work, "rev-parse", "HEAD")
    assert git(work, "status", "--short").split("\n") == [" M notes.txt", "A  staged.txt"]
    assert gh_calls(work) == ""


def test_nothing_to_do(work):
    before = git(work, "rev-parse", "HEAD")
    done = publish(work, "--merge")
    assert done.returncode == 0
    assert git(work, "rev-parse", "HEAD") == before
    assert "pr merge" not in gh_calls(work)


def test_pushes_commits_a_session_left_behind(work):
    (work / "notes.txt").write_text("two\n")
    git(work, "commit", "-q", "-m", "work", "--", "notes.txt")
    assert publish(work).returncode == 0
    assert git(work, "ls-remote", "origin", "refs/heads/samad").split()[0] == git(work, "rev-parse", "HEAD")


@pytest.mark.parametrize("content", [
    line(9) + line(2),                      # a published line rewritten
    line(1) + line(2).rstrip("\n"),         # last line still being written
    line(1) + "not json\n",
])
def test_refuses_a_file_it_should_not_publish(work, content):
    (work / FILE).write_text(content)
    before = git(work, "rev-parse", "HEAD")
    done = publish(work, "--merge")
    assert done.returncode == 1
    assert git(work, "rev-parse", "HEAD") == before
    assert gh_calls(work) == ""


def test_leaves_another_branch_alone(work):
    git(work, "checkout", "-q", "-b", "experiment")
    add_line(work)
    done = publish(work)
    assert done.returncode == 3
    assert "not on samad" in done.stderr
    assert git(work, "status", "--short") == f" M {FILE}"


def test_dry_run_changes_nothing(work):
    add_line(work)
    before = git(work, "rev-parse", "HEAD")
    done = publish(work, "--merge", "--dry-run")
    assert done.returncode == 0
    assert "would commit 1 new checkpoint line(s)" in done.stdout
    assert git(work, "rev-parse", "HEAD") == before
    assert git(work, "ls-remote", "origin", "refs/heads/samad").split()[0] == before
    assert gh_calls(work) == ""


def test_merges_when_only_the_checkpoints_differ(work):
    add_line(work)
    done = publish(work, "--merge")
    assert done.returncode == 0, done.stderr
    head = git(work, "rev-parse", "HEAD")
    calls = gh_calls(work)
    assert "pr create --base main --head samad --title Ledger checkpoints through 2026-01-02T00:00:00Z" in calls
    assert f"pr merge 7 --merge --match-head-commit {head}" in calls


def test_code_is_never_merged(work):
    (work / "notes.txt").write_text("two\n")
    git(work, "commit", "-q", "-m", "work", "--", "notes.txt")
    add_line(work)
    done = publish(work, "--merge")
    assert done.returncode == 0
    assert "left for a pull request made by hand" in done.stdout
    assert git(work, "ls-remote", "origin", "refs/heads/samad").split()[0] == git(work, "rev-parse", "HEAD")
    assert gh_calls(work) == ""


@pytest.mark.parametrize("checks", ["fail", "pending", ""])
def test_no_merge_unless_ci_passed(work, checks, monkeypatch):
    monkeypatch.setenv("GH_CHECKS", checks)
    add_line(work)
    done = publish(work, "--merge")
    assert done.returncode == 1
    assert "pr merge" not in gh_calls(work)
