"""The chronological bout table every forecaster and backtest reads.

One row per completed bout, ordered by (event date, event id, reverse card
position) so that — as far as the data lets us know — bouts appear in the
order they were fought: earlier events first and, within an event, the
prelims before the main event.

Only facts fixed before the opening bell or recorded as the official result
are exposed here. Per-fight statistics are loaded separately by the feature
builder, which is responsible for only ever looking backwards in time.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from datetime import date

__all__ = ["BoutRow", "load_bouts"]


@dataclass(frozen=True)
class BoutRow:
    fight_id: int
    event_id: int
    day: date
    fighter_a: int
    fighter_b: int
    outcome: str            # 'a' | 'b' | 'draw' | 'nc'
    method: str | None
    weight_class: str | None
    gender: str | None
    is_title_fight: bool
    scheduled_rounds: int | None
    end_round: int | None
    duration_s: int | None

    @property
    def decisive(self) -> bool:
        """A bout with a winner — the only kind a win-probability forecast is scored on."""
        return self.outcome in ("a", "b")


def load_bouts(conn: sqlite3.Connection, *, until: date | None = None) -> list[BoutRow]:
    """All completed bouts in fight order, optionally only those before ``until``."""
    rows = conn.execute(
        """SELECT f.fight_id, f.event_id, e.event_date, f.fighter_a_id, f.fighter_b_id,
                  f.outcome, f.method, f.weight_class, f.gender, f.is_title_fight,
                  f.scheduled_rounds, f.end_round, f.duration_s
           FROM fights f JOIN events e USING (event_id)
           WHERE f.status = 'completed' AND (? IS NULL OR e.event_date < ?)
           ORDER BY e.event_date, e.event_id, f.card_position DESC, f.fight_id""",
        (until.isoformat() if until else None,) * 2,
    ).fetchall()
    return [
        BoutRow(r[0], r[1], date.fromisoformat(r[2]), r[3], r[4], r[5], r[6], r[7], r[8],
                bool(r[9]), r[10], r[11], r[12])
        for r in rows
    ]
