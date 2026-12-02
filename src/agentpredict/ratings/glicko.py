"""A Glicko-1 style rating: an Elo rating plus an explicit uncertainty (RD).

Compared with Elo, each fighter carries a *rating deviation* — roughly the
standard error of the rating, in rating points. Two things follow that suit a
sport with few bouts per fighter:

* A newcomer (large RD) moves a lot on each result; an established fighter
  (small RD) moves little. The step size is derived, not hand-tuned per bout
  count.
* Time away widens the RD again (``rd² += drift² · days``), so a long layoff
  makes the system less sure without assuming the fighter got worse.

Every bout is treated as its own rating period, and both fighters are updated
from their pre-bout values (Glickman 1999). Glicko-2's volatility term is
deliberately omitted: with two or three bouts a year it cannot be estimated.

``rate`` is a pure fold over chronologically ordered bouts, like the Elo
engine, and reuses its :class:`~agentpredict.ratings.elo.Bout` record.
"""

from __future__ import annotations

import math
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from datetime import date

from agentpredict.ratings.elo import DRAW, NO_CONTEST, WIN_A, WIN_B, Bout

__all__ = ["GlickoConfig", "GlickoRatedBout", "GlickoSystem", "win_probability"]

_Q = math.log(10) / 400


@dataclass(frozen=True)
class GlickoConfig:
    initial: float = 1500.0
    initial_rd: float = 200.0
    min_rd: float = 40.0
    # RD growth with inactivity: rd² grows by drift_per_day² for each idle day,
    # capped at ``initial_rd`` (we never know less than we do about a newcomer).
    drift_per_day: float = 3.0
    # The winner's score by method of victory (default 1.0). Lets a split
    # decision count as less than a full win; the loser gets the complement.
    outcome_scores: Mapping[str, float] = field(default_factory=dict)


@dataclass(frozen=True)
class GlickoRatedBout:
    bout_id: int | str
    pre_a: float
    pre_b: float
    rd_pre_a: float
    rd_pre_b: float
    expected_a: float
    post_a: float
    post_b: float
    rd_post_a: float
    rd_post_b: float


def _g(rd: float) -> float:
    return 1 / math.sqrt(1 + 3 * _Q * _Q * rd * rd / (math.pi * math.pi))


def win_probability(rating_a: float, rd_a: float, rating_b: float, rd_b: float) -> float:
    """P(A beats B) from two ratings, flattened toward 0.5 by their combined uncertainty."""
    return 1 / (1 + 10 ** (-_g(math.hypot(rd_a, rd_b)) * (rating_a - rating_b) / 400))


class GlickoSystem:
    def __init__(self, config: GlickoConfig | None = None) -> None:
        self.config = config or GlickoConfig()
        self.ratings: dict[int | str, float] = {}
        self.deviations: dict[int | str, float] = {}
        self.last_fought: dict[int | str, date] = {}

    # ── queries ──────────────────────────────────────────────────────────────

    def rating(self, fighter: int | str) -> float:
        return self.ratings.get(fighter, self.config.initial)

    def deviation(self, fighter: int | str, on: date | None = None) -> float:
        """Rating deviation, widened for the time since the last bout as of ``on``."""
        cfg = self.config
        rd = self.deviations.get(fighter, cfg.initial_rd)
        last = self.last_fought.get(fighter)
        if on is None or last is None:
            return rd
        idle_days = max(0, (on - last).days)
        return min(cfg.initial_rd, math.sqrt(rd * rd + cfg.drift_per_day**2 * idle_days))

    def predict(self, fighter_a: int | str, fighter_b: int | str, on: date | None = None) -> float:
        """P(A beats B), flattened toward 0.5 by the combined uncertainty."""
        return win_probability(self.rating(fighter_a), self.deviation(fighter_a, on),
                               self.rating(fighter_b), self.deviation(fighter_b, on))

    # ── updates ──────────────────────────────────────────────────────────────

    def rate(self, bouts: Iterable[Bout]) -> list[GlickoRatedBout]:
        out = []
        previous: date | None = None
        for bout in bouts:
            if previous is not None and bout.day < previous:
                raise ValueError(
                    f"bouts must be chronological: {bout.bout_id} on {bout.day} follows {previous}"
                )
            previous = bout.day
            out.append(self.update(bout))
        return out

    def update(self, bout: Bout) -> GlickoRatedBout:
        if bout.fighter_a == bout.fighter_b:
            raise ValueError(f"bout {bout.bout_id}: a fighter cannot fight themselves")
        if bout.outcome not in (WIN_A, WIN_B, DRAW, NO_CONTEST):
            raise ValueError(f"bout {bout.bout_id}: unknown outcome {bout.outcome!r}")
        a, b = bout.fighter_a, bout.fighter_b
        r_a, r_b = self.rating(a), self.rating(b)
        rd_a, rd_b = self.deviation(a, bout.day), self.deviation(b, bout.day)
        expected_a = self._expected(r_a, r_b, math.hypot(rd_a, rd_b))

        if bout.outcome == NO_CONTEST:
            post_a, post_b, post_rd_a, post_rd_b = r_a, r_b, rd_a, rd_b
        else:
            score_a = self._score_a(bout)
            post_a, post_rd_a = self._step(r_a, rd_a, r_b, rd_b, score_a)
            post_b, post_rd_b = self._step(r_b, rd_b, r_a, rd_a, 1 - score_a)

        for fighter, rating, rd in ((a, post_a, post_rd_a), (b, post_b, post_rd_b)):
            self.ratings[fighter] = rating
            self.deviations[fighter] = rd
            self.last_fought[fighter] = bout.day
        return GlickoRatedBout(bout.bout_id, r_a, r_b, rd_a, rd_b, expected_a,
                               post_a, post_b, post_rd_a, post_rd_b)

    # ── internals ────────────────────────────────────────────────────────────

    def _score_a(self, bout: Bout) -> float:
        if bout.outcome == DRAW:
            return 0.5
        winner_score = self.config.outcome_scores.get(bout.method, 1.0) if bout.method else 1.0
        return winner_score if bout.outcome == WIN_A else 1 - winner_score

    @staticmethod
    def _expected(rating: float, opponent: float, opponent_rd: float) -> float:
        return 1 / (1 + 10 ** (-_g(opponent_rd) * (rating - opponent) / 400))

    def _step(self, rating: float, rd: float, opponent: float, opponent_rd: float,
              score: float) -> tuple[float, float]:
        g = _g(opponent_rd)
        expected = self._expected(rating, opponent, opponent_rd)
        information = _Q * _Q * g * g * expected * (1 - expected)   # 1 / d²
        variance = 1 / (1 / (rd * rd) + information)
        new_rating = rating + _Q * variance * g * (score - expected)
        return new_rating, max(self.config.min_rd, math.sqrt(variance))
