"""Consistent snapshots of the database, and the check that makes them safe to keep.

The forecast ledger cannot be rebuilt from any source: if the database file is
lost, so is every forecast issued so far. ``snapshot`` copies the live
database with SQLite's online backup (safe while other connections write),
verifies the ledger chain in the copy, and only then gives it its final name.
"""

from __future__ import annotations

import json
import sqlite3
from datetime import UTC, datetime
from pathlib import Path

from agentpredict import ledger

__all__ = ["snapshot", "prune", "verify_checkpoints"]

_PREFIX = "agentpredict-"
_SUFFIX = ".sqlite"


def snapshot(db_path: Path | str, dest_dir: Path | str, *, now: datetime | None = None) -> Path:
    """Write ``agentpredict-YYYYMMDDTHHMMSSZ.sqlite`` into ``dest_dir`` and return its path.

    Raises :class:`ledger.LedgerError` (leaving no file behind) if the copy's
    ledger does not verify.
    """
    dest_dir = Path(dest_dir)
    dest_dir.mkdir(parents=True, exist_ok=True)
    stamp = (now or datetime.now(UTC)).astimezone(UTC).strftime("%Y%m%dT%H%M%SZ")
    final = dest_dir / f"{_PREFIX}{stamp}{_SUFFIX}"
    partial = final.with_suffix(".partial")
    partial.unlink(missing_ok=True)
    source = sqlite3.connect(f"file:{Path(db_path)}?mode=ro", uri=True)
    try:
        copy = sqlite3.connect(partial)
        try:
            source.backup(copy)
            copy.row_factory = sqlite3.Row
            ledger.verify(copy)
        except Exception:
            copy.close()
            partial.unlink(missing_ok=True)
            raise
        copy.close()
    finally:
        source.close()
    partial.replace(final)
    return final


def prune(dest_dir: Path | str, *, keep: int) -> list[Path]:
    """Delete all but the newest ``keep`` snapshots; returns what was removed."""
    if keep < 1:
        raise ValueError("keep must be at least 1")
    snapshots = sorted(Path(dest_dir).glob(f"{_PREFIX}*{_SUFFIX}"))
    stale = snapshots[:-keep]
    for path in stale:
        path.unlink()
    return stale


def verify_checkpoints(conn: sqlite3.Connection, path: Path | str) -> int:
    """Check the ledger against every published head in a checkpoint file.

    Each line must name the hash of the entry at that position in the chain:
    a ledger that was rewritten after a head was published fails here even if
    its own chain is internally consistent. Returns the number of lines checked.
    """
    path = Path(path)
    if not path.exists():
        return 0
    by_hash = {entry.entry_hash: entry.forecast_id for entry in ledger.entries(conn)}
    checked = 0
    for number, raw in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
        if not raw.strip():
            continue
        line = json.loads(raw)
        where = by_hash.get(line["entry_hash"])
        if where is None:
            raise ledger.LedgerError(
                f"{path.name} line {number}: published head {line['entry_hash']} "
                "is not in the ledger")
        if "entries" in line and line["entries"] != where:
            raise ledger.LedgerError(
                f"{path.name} line {number}: head published at entry {line['entries']} "
                f"is now at entry {where}")
        checked += 1
    return checked
