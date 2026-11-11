"""The append-only, hash-chained forecast ledger.

Every published probability is written here once and never changed. Entry
hashes form a chain::

    entry_hash = SHA-256( prev_hash || "\\n" || canonical_json(entry) )

where the first entry's ``prev_hash`` is 64 zeros. Because each hash covers
its predecessor, publishing only the latest hash (the "head") commits us to
the entire history: anyone holding an old head can check that today's ledger
still contains it, and anyone can recompute the chain from the public export.

Forecasts may be re-issued (new information, late replacement); a re-issue is
a new entry, and scoring uses the last entry issued before the bout — the
earlier ones stay visible.
"""

from __future__ import annotations

import hashlib
import json
import sqlite3
from collections.abc import Iterator, Mapping
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

__all__ = ["GENESIS_HASH", "LedgerEntry", "LedgerError", "append", "head", "verify", "entries"]

GENESIS_HASH = "0" * 64
_PROB_DECIMALS = 6


class LedgerError(Exception):
    pass


@dataclass(frozen=True)
class LedgerEntry:
    forecast_id: int
    fight_id: int
    forecaster: str
    issued_at: str
    prob_a: float
    detail_json: str
    prev_hash: str
    entry_hash: str


def canonical_json(value: Any) -> str:
    """Deterministic JSON: sorted keys, no insignificant whitespace, ASCII only."""
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=True, allow_nan=False)


def _payload(fight_id: int, forecaster: str, issued_at: str, prob_a: float, detail_json: str) -> str:
    return canonical_json(
        {
            "detail": json.loads(detail_json),
            "fight_id": fight_id,
            "forecaster": forecaster,
            "issued_at": issued_at,
            "prob_a": f"{prob_a:.{_PROB_DECIMALS}f}",
        }
    )


def compute_hash(prev_hash: str, fight_id: int, forecaster: str, issued_at: str,
                 prob_a: float, detail_json: str) -> str:
    payload = _payload(fight_id, forecaster, issued_at, prob_a, detail_json)
    return hashlib.sha256(f"{prev_hash}\n{payload}".encode()).hexdigest()


def head(conn: sqlite3.Connection) -> tuple[int, str] | None:
    """(forecast_id, entry_hash) of the latest entry, or None for an empty ledger."""
    row = conn.execute(
        "SELECT forecast_id, entry_hash FROM forecasts ORDER BY forecast_id DESC LIMIT 1"
    ).fetchone()
    return (row[0], row[1]) if row else None


def append(
    conn: sqlite3.Connection,
    *,
    fight_id: int,
    forecaster: str,
    prob_a: float,
    detail: Mapping[str, Any] | None = None,
    issued_at: datetime | None = None,
) -> LedgerEntry:
    """Append one forecast. The caller owns the transaction boundary via ``conn``."""
    if not 0 < prob_a < 1:
        raise LedgerError(f"prob_a must be strictly between 0 and 1: {prob_a}")
    if not forecaster or "\n" in forecaster:
        raise LedgerError(f"invalid forecaster id: {forecaster!r}")
    prob_a = round(prob_a, _PROB_DECIMALS)
    issued = (issued_at or datetime.now(UTC)).astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
    detail_json = canonical_json(dict(detail or {}))

    # IMMEDIATE takes the write lock before reading the head, so two writers
    # can never chain from the same predecessor.
    started_here = not conn.in_transaction
    if started_here:
        conn.execute("BEGIN IMMEDIATE")
    try:
        current = head(conn)
        prev_hash = current[1] if current else GENESIS_HASH
        if current:
            last_issued = conn.execute(
                "SELECT issued_at FROM forecasts WHERE forecast_id = ?", (current[0],)
            ).fetchone()[0]
            if issued < last_issued:
                raise LedgerError(
                    f"issued_at {issued} precedes the ledger head ({last_issued}); "
                    "entries must be appended in time order"
                )
        entry_hash = compute_hash(prev_hash, fight_id, forecaster, issued, prob_a, detail_json)
        cur = conn.execute(
            """INSERT INTO forecasts
                   (fight_id, forecaster, issued_at, prob_a, detail_json, prev_hash, entry_hash)
               VALUES (?, ?, ?, ?, ?, ?, ?)""",
            (fight_id, forecaster, issued, prob_a, detail_json, prev_hash, entry_hash),
        )
        if started_here:
            conn.execute("COMMIT")
    except Exception:
        if started_here:
            conn.execute("ROLLBACK")
        raise
    return LedgerEntry(cur.lastrowid, fight_id, forecaster, issued, prob_a, detail_json,
                       prev_hash, entry_hash)


def entries(conn: sqlite3.Connection) -> Iterator[LedgerEntry]:
    for row in conn.execute(
        """SELECT forecast_id, fight_id, forecaster, issued_at, prob_a, detail_json,
                  prev_hash, entry_hash
           FROM forecasts ORDER BY forecast_id"""
    ):
        yield LedgerEntry(*row)


def verify(conn: sqlite3.Connection, *, expect_contains: str | None = None) -> int:
    """Recompute the whole chain; returns the number of entries verified.

    Raises :class:`LedgerError` at the first entry whose hash, link, or time
    order is wrong. If ``expect_contains`` is given (a previously published
    head), also require that hash to be present in the chain.
    """
    prev_hash, prev_issued, count, seen_expected = GENESIS_HASH, "", 0, expect_contains is None
    for entry in entries(conn):
        if entry.prev_hash != prev_hash:
            raise LedgerError(f"forecast {entry.forecast_id}: broken link to its predecessor")
        recomputed = compute_hash(entry.prev_hash, entry.fight_id, entry.forecaster,
                                  entry.issued_at, entry.prob_a, entry.detail_json)
        if recomputed != entry.entry_hash:
            raise LedgerError(f"forecast {entry.forecast_id}: content does not match its hash")
        if entry.issued_at < prev_issued:
            raise LedgerError(f"forecast {entry.forecast_id}: issued before its predecessor")
        if entry.entry_hash == expect_contains:
            seen_expected = True
        prev_hash, prev_issued, count = entry.entry_hash, entry.issued_at, count + 1
    if not seen_expected:
        raise LedgerError(f"published head {expect_contains} is not in the ledger")
    return count
