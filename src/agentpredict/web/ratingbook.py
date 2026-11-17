"""Results-only Elo ratings for every fighter, computed in memory.

The whole of UFC history rates in well under a second, so the site rebuilds
this book whenever the database file changes instead of reading a derived
table. It supplies rankings, rating histories, and the baseline estimate shown
for a bout until a ledger forecast exists.

Experiment E-001 (docs/EXPERIMENTS.md) is the evidence for how good this is:
about 56–57% accuracy, clearly worse than the market. It is presented on the
site as a rating, never as the forecast.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from datetime import date, timedelta

from agentpredict.modeling.dataset import load_bouts
from agentpredict.ratings.elo import Bout, EloConfig, EloSystem

__all__ = ["RatingBook", "RatingPoint", "RankedFighter", "ACTIVE_WINDOW"]

# A fighter with no bout in this long is left out of rankings (not out of ratings).
ACTIVE_WINDOW = timedelta(days=730)
CONFIG = EloConfig(k=40.0)


@dataclass(frozen=True)
class RatingPoint:
    fight_id: int
    day: date
    pre: float
    post: float
    win_prob: float     # this fighter's pre-fight win probability under the ratings


@dataclass(frozen=True)
class RankedFighter:
    rank: int
    fighter_id: int
    rating: float
    peak: float
    bouts: int
    last_fought: date


class RatingBook:
    def __init__(self, conn: sqlite3.Connection) -> None:
        self._elo = EloSystem(CONFIG)
        self.history: dict[int, list[RatingPoint]] = {}
        self.division: dict[int, str] = {}       # division of each fighter's latest bout
        for bout in load_bouts(conn):
            rated = self._elo.update(Bout(bout.fight_id, bout.day, bout.fighter_a, bout.fighter_b,
                                          bout.outcome, bout.method))
            self.history.setdefault(bout.fighter_a, []).append(
                RatingPoint(bout.fight_id, bout.day, rated.pre_a, rated.post_a, rated.expected_a))
            self.history.setdefault(bout.fighter_b, []).append(
                RatingPoint(bout.fight_id, bout.day, rated.pre_b, rated.post_b,
                            1.0 - rated.expected_a))
            if bout.weight_class:
                self.division[bout.fighter_a] = bout.weight_class
                self.division[bout.fighter_b] = bout.weight_class
        self.by_fight: dict[int, dict[int, RatingPoint]] = {}
        for fighter_id, points in self.history.items():
            for point in points:
                self.by_fight.setdefault(point.fight_id, {})[fighter_id] = point

    def rating(self, fighter_id: int) -> float | None:
        points = self.history.get(fighter_id)
        return points[-1].post if points else None

    def peak(self, fighter_id: int) -> float | None:
        points = self.history.get(fighter_id)
        return max(p.post for p in points) if points else None

    def predict(self, fighter_a: int, fighter_b: int) -> float:
        """P(A beats B) from current ratings; newcomers start at the initial rating."""
        return self._elo.predict(fighter_a, fighter_b)

    def rankings(self, division: str, *, on: date) -> list[RankedFighter]:
        rows = []
        for fighter_id, points in self.history.items():
            last = points[-1]
            if self.division.get(fighter_id) != division or on - last.day > ACTIVE_WINDOW:
                continue
            rows.append((last.post, fighter_id, max(p.post for p in points), len(points), last.day))
        rows.sort(reverse=True)
        return [RankedFighter(i, fid, rating, peak, n, day)
                for i, (rating, fid, peak, n, day) in enumerate(rows, start=1)]

    def rank_of(self, fighter_id: int, *, on: date) -> tuple[int, str] | None:
        division = self.division.get(fighter_id)
        if division is None:
            return None
        for row in self.rankings(division, on=on):
            if row.fighter_id == fighter_id:
                return row.rank, division
        return None
