"""Issue forecasts to the ledger for upcoming bouts.

A *source* looks at one scheduled bout and proposes a probability for fighter
A, or declines. :func:`issue` appends a proposal to the ledger when that
forecaster has no entry for the bout yet, or its number has moved by at least
``min_change`` since its last entry. Nothing is appended for a bout once its
lock has passed, so the entry that gets graded is always one that existed
before the card.

The ledger is append-only: a revised forecast is a new entry, and the earlier
one stays on the record.
"""

from __future__ import annotations

import sqlite3
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from typing import Any

from agentpredict import ledger
from agentpredict.markets import archive

__all__ = [
    "LOCK_TIME",
    "MIN_CHANGE",
    "IssueReport",
    "Proposal",
    "Source",
    "checkpoint",
    "issue",
    "lock_time",
    "market_source",
]

# The latest forecast issued before this time on the event's date is the one graded.
# Noon UTC is before the first bout of any card the UFC has run, in any time zone.
LOCK_TIME = "T12:00:00Z"

# A forecaster's entry for a bout is re-issued only when it moves this much.
MIN_CHANGE = 0.01

# A market price older than this is not a statement about now.
MAX_QUOTE_AGE = timedelta(hours=6)


@dataclass(frozen=True)
class Proposal:
    forecaster: str
    prob_a: float
    detail: Mapping[str, Any] = field(default_factory=dict)


Source = Callable[[sqlite3.Connection, sqlite3.Row, datetime], Proposal | None]


@dataclass
class IssueReport:
    issued: list[dict] = field(default_factory=list)
    unchanged: int = 0
    declined: int = 0
    bouts: int = 0

    def as_dict(self) -> dict:
        return {"bouts_open": self.bouts, "issued": self.issued, "unchanged": self.unchanged,
                "declined": self.declined}


def lock_time(event_date: str) -> str:
    """ISO timestamp after which forecasts for a card on ``event_date`` no longer count."""
    return event_date + LOCK_TIME


def _stamp(moment: datetime) -> str:
    return moment.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def market_source(conn: sqlite3.Connection, bout: sqlite3.Row, now: datetime) -> Proposal | None:
    """The Polymarket midpoint, when the quote is firm and recent."""
    view = archive.market_view(conn, bout["fight_id"], as_of=_stamp(now))
    if view is None or not view.firm or view.prob_a is None or not 0 < view.prob_a < 1:
        return None
    if view.observed_at < _stamp(now - MAX_QUOTE_AGE):
        return None
    return Proposal(f"market/{view.venue}", view.prob_a, {
        "observed_at": view.observed_at, "spread": view.spread, "volume": view.volume,
        "market": view.venue_slug})


def open_bouts(conn: sqlite3.Connection, now: datetime) -> list[sqlite3.Row]:
    """Scheduled bouts whose lock is still ahead, soonest card first."""
    return conn.execute(
        """SELECT f.fight_id, f.fighter_a_id, f.fighter_b_id, f.weight_class, f.is_title_fight,
                  f.scheduled_rounds, e.event_date, e.name AS event_name
           FROM fights f JOIN events e USING (event_id)
           WHERE f.status = 'scheduled' AND e.status = 'scheduled'
             AND e.event_date || ? > ?
           ORDER BY e.event_date, f.card_position, f.fight_id""",
        (LOCK_TIME, _stamp(now))).fetchall()


def _last_prob(conn: sqlite3.Connection, fight_id: int, forecaster: str) -> float | None:
    row = conn.execute(
        """SELECT prob_a FROM forecasts WHERE fight_id = ? AND forecaster = ?
           ORDER BY forecast_id DESC LIMIT 1""", (fight_id, forecaster)).fetchone()
    return row[0] if row else None


def issue(conn: sqlite3.Connection, sources: Iterable[Source], *, now: datetime | None = None,
          min_change: float = MIN_CHANGE, dry_run: bool = False) -> IssueReport:
    """Ask every source about every open bout and append what is new."""
    now = now or datetime.now(UTC)
    sources = list(sources)
    report = IssueReport()
    bouts = open_bouts(conn, now)
    report.bouts = len(bouts)
    for bout in bouts:
        for source in sources:
            proposal = source(conn, bout, now)
            if proposal is None:
                report.declined += 1
                continue
            previous = _last_prob(conn, bout["fight_id"], proposal.forecaster)
            if previous is not None and abs(proposal.prob_a - previous) < min_change:
                report.unchanged += 1
                continue
            entry = {"fight_id": bout["fight_id"], "forecaster": proposal.forecaster,
                     "prob_a": round(proposal.prob_a, 6), "previous": previous}
            if not dry_run:
                written = ledger.append(
                    conn, fight_id=bout["fight_id"], forecaster=proposal.forecaster,
                    prob_a=proposal.prob_a, detail=proposal.detail, issued_at=now)
                entry["entry_hash"] = written.entry_hash
            report.issued.append(entry)
    return report


def checkpoint(conn: sqlite3.Connection, anchor: str, anchor_ref: str | None = None, *,
               now: datetime | None = None) -> tuple[int, str] | None:
    """Record that the current chain head was published somewhere (``anchor``)."""
    head = ledger.head(conn)
    if head is None:
        return None
    with conn:
        conn.execute(
            """INSERT INTO ledger_checkpoints (created_at, forecast_id, entry_hash, anchor, anchor_ref)
               VALUES (?, ?, ?, ?, ?)""",
            (_stamp(now or datetime.now(UTC)), head[0], head[1], anchor, anchor_ref))
    return head
