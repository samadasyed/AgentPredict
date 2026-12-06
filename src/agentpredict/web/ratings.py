"""Read side of the rating tables that ``ap rate`` writes.

The site never computes ratings: it reads ``fighter_current_rating`` and
``fighter_rating_history`` (Glicko-style, experiment E-003). A rating is shown
as a rating, with its deviation; the forecast for a bout comes from the
ledger, and the number derived here is only a stand-in until one is frozen.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from datetime import date

from agentpredict.modeling.features import FeatureConfig
from agentpredict.ratings.glicko import win_probability

__all__ = ["Ratings", "RatingPoint", "RankedFighter", "FALLBACK_KEY"]

FALLBACK_KEY = "rating/glicko"
_CONFIG = FeatureConfig().glicko


@dataclass(frozen=True)
class RatingPoint:
    fight_id: int
    pre: float
    post: float
    rd_pre: float
    win_prob: float | None     # this fighter's pre-bout win probability under the ratings


@dataclass(frozen=True)
class RankedFighter:
    rank: int
    fighter_id: int
    rating: float
    rd: float
    peak: float
    bouts: int
    last_fought: date
    booked: bool               # has a scheduled bout


# A fighter is listed in the division of their next scheduled bout when it has
# one of the listed divisions, else in the division of their last bout; anyone
# with a bout booked counts as active however long they have been away.
_RANKED_SQL = """
WITH booked AS (
    SELECT fighter_id, weight_class,
           ROW_NUMBER() OVER (PARTITION BY fighter_id ORDER BY event_date, fight_id) AS n
    FROM (SELECT f.fighter_a_id AS fighter_id, f.weight_class, e.event_date, f.fight_id
          FROM fights f JOIN events e USING (event_id) WHERE f.status = 'scheduled'
          UNION ALL
          SELECT f.fighter_b_id, f.weight_class, e.event_date, f.fight_id
          FROM fights f JOIN events e USING (event_id) WHERE f.status = 'scheduled')
)
SELECT r.fighter_id, r.rating, r.rd, r.bouts, r.last_fight_date,
       b.fighter_id IS NOT NULL AS booked,
       COALESCE(b.weight_class, r.weight_class) AS division
FROM fighter_current_rating r
LEFT JOIN booked b ON b.fighter_id = r.fighter_id AND b.n = 1
WHERE r.is_active = 1 OR b.fighter_id IS NOT NULL
"""


class Ratings:
    def __init__(self, conn: sqlite3.Connection) -> None:
        self._conn = conn
        self._ranked: dict[str, list[RankedFighter]] | None = None

    # ── one fighter ──────────────────────────────────────────────────────────

    def current(self, fighter_id: int) -> sqlite3.Row | None:
        return self._conn.execute(
            "SELECT * FROM fighter_current_rating WHERE fighter_id = ?", (fighter_id,)).fetchone()

    def rating(self, fighter_id: int) -> float | None:
        row = self.current(fighter_id)
        return row["rating"] if row else None

    def peak(self, fighter_id: int) -> float | None:
        return self._conn.execute(
            "SELECT MAX(rating_post) FROM fighter_rating_history WHERE fighter_id = ?",
            (fighter_id,)).fetchone()[0]

    def history(self, fighter_id: int) -> dict[int, RatingPoint]:
        """The fighter's rating around each of their bouts, keyed by fight id."""
        rows = self._conn.execute(
            """SELECT mine.fight_id, mine.rating_pre, mine.rating_post, mine.rd_pre,
                      theirs.rating_pre AS opp_pre, theirs.rd_pre AS opp_rd
               FROM fighter_rating_history mine
               LEFT JOIN fighter_rating_history theirs
                 ON theirs.fight_id = mine.fight_id AND theirs.fighter_id <> mine.fighter_id
               WHERE mine.fighter_id = ?""", (fighter_id,)).fetchall()
        return {
            row["fight_id"]: RatingPoint(
                row["fight_id"], row["rating_pre"], row["rating_post"], row["rd_pre"],
                win_probability(row["rating_pre"], row["rd_pre"], row["opp_pre"], row["opp_rd"])
                if row["opp_pre"] is not None and row["rd_pre"] is not None
                and row["opp_rd"] is not None else None)
            for row in rows}

    def before(self, fight_id: int, fighter_id: int) -> float | None:
        """The fighter's rating going into a completed bout."""
        row = self._conn.execute(
            "SELECT rating_pre FROM fighter_rating_history WHERE fight_id = ? AND fighter_id = ?",
            (fight_id, fighter_id)).fetchone()
        return row[0] if row else None

    # ── two fighters ─────────────────────────────────────────────────────────

    def predict(self, fighter_a: int, fighter_b: int) -> float:
        """P(A beats B) from current ratings; a newcomer gets the starting rating."""
        values = []
        for fighter_id in (fighter_a, fighter_b):
            row = self.current(fighter_id)
            values += ([row["rating"], row["rd"] if row["rd"] is not None else _CONFIG.initial_rd]
                       if row else [_CONFIG.initial, _CONFIG.initial_rd])
        return win_probability(*values)

    # ── divisions ────────────────────────────────────────────────────────────

    def _divisions(self) -> dict[str, list[RankedFighter]]:
        if self._ranked is None:
            peaks = dict(self._conn.execute(
                "SELECT fighter_id, MAX(rating_post) FROM fighter_rating_history "
                "GROUP BY fighter_id").fetchall())
            grouped: dict[str, list[sqlite3.Row]] = {}
            for row in self._conn.execute(_RANKED_SQL):
                if row["division"]:
                    grouped.setdefault(row["division"], []).append(row)
            self._ranked = {
                division: [
                    RankedFighter(rank, row["fighter_id"], row["rating"],
                                  row["rd"] if row["rd"] is not None else _CONFIG.initial_rd,
                                  peaks.get(row["fighter_id"], row["rating"]), row["bouts"],
                                  date.fromisoformat(row["last_fight_date"]), bool(row["booked"]))
                    for rank, row in enumerate(
                        sorted(rows, key=lambda r: (-r["rating"], r["fighter_id"])), start=1)]
                for division, rows in grouped.items()}
        return self._ranked

    def rankings(self, division: str) -> list[RankedFighter]:
        return self._divisions().get(division, [])

    def rank_of(self, fighter_id: int) -> tuple[int, str] | None:
        for division, rows in self._divisions().items():
            for row in rows:
                if row.fighter_id == fighter_id:
                    return row.rank, division
        return None
