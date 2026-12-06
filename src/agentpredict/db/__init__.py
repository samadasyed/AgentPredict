"""SQLite access and schema migrations.

SQLite is the canonical store: one file, zero services, trivially backed up,
and far more than fast enough for a database of ~10^4 fights. Schema changes
are plain numbered SQL files in ``migrations/`` applied in order exactly once.
"""

from __future__ import annotations

import sqlite3
from importlib import resources
from pathlib import Path

__all__ = ["connect", "migrate", "applied_migrations"]


def connect(path: Path | str, *, read_only: bool = False) -> sqlite3.Connection:
    """Open the database with the pragmas every caller should have.

    WAL lets the web process read while a worker writes; foreign keys are off
    by default in SQLite and must be enabled per connection.
    """
    if read_only:
        conn = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
    else:
        Path(path).parent.mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(path)
        conn.execute("PRAGMA journal_mode = WAL")
        conn.execute("PRAGMA synchronous = NORMAL")
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    conn.execute("PRAGMA busy_timeout = 15000")
    return conn


def _migration_files() -> list[tuple[int, str, str]]:
    """(version, name, sql) for every bundled migration, ordered by version."""
    out = []
    for entry in resources.files(__package__).joinpath("migrations").iterdir():
        if not entry.name.endswith(".sql"):
            continue
        version = int(entry.name.split("_", 1)[0])
        out.append((version, entry.name, entry.read_text(encoding="utf-8")))
    out.sort()
    versions = [v for v, _, _ in out]
    if len(set(versions)) != len(versions):
        raise RuntimeError(f"duplicate migration version numbers: {versions}")
    return out


def applied_migrations(conn: sqlite3.Connection) -> set[int]:
    conn.execute(
        """CREATE TABLE IF NOT EXISTS schema_migrations (
               version    INTEGER PRIMARY KEY,
               name       TEXT NOT NULL,
               applied_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now'))
           )"""
    )
    return {row[0] for row in conn.execute("SELECT version FROM schema_migrations")}


def migrate(conn: sqlite3.Connection) -> list[str]:
    """Apply pending migrations; returns the names applied (empty if current).

    Each migration runs in its own transaction together with its bookkeeping
    row, so an interrupted run leaves the schema at a clean version boundary.
    """
    done = applied_migrations(conn)
    applied = []
    for version, name, sql in _migration_files():
        if version in done:
            continue
        try:
            conn.execute("BEGIN")
            for statement in _split_statements(sql):
                conn.execute(statement)
            conn.execute(
                "INSERT INTO schema_migrations (version, name) VALUES (?, ?)", (version, name)
            )
            conn.execute("COMMIT")
        except Exception:
            conn.execute("ROLLBACK")
            raise
        applied.append(name)
    return applied


def _split_statements(sql: str) -> list[str]:
    """Split a migration into statements (``executescript`` would auto-commit).

    Uses sqlite3.complete_statement so semicolons inside triggers or string
    literals do not split a statement early.
    """
    statements, buf = [], ""
    for line in sql.splitlines(keepends=True):
        buf += line
        if sqlite3.complete_statement(buf):
            stripped = buf.strip()
            if stripped and not _is_only_comments(stripped):
                statements.append(stripped)
            buf = ""
    if buf.strip() and not _is_only_comments(buf.strip()):
        raise ValueError(f"migration ends with an incomplete statement: {buf.strip()[:80]!r}")
    return statements


def _is_only_comments(sql: str) -> bool:
    return all(not ln.strip() or ln.strip().startswith("--") for ln in sql.splitlines())
