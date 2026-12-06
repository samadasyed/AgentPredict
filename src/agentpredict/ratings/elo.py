"""Elo ratings for MMA, with the adjustments the sport actually needs.

Plain chess Elo assumes frequent games and stable skill. Fighters compete two
or three times a year, debut with unknown ability, and age, so three
extensions are supported (each can be switched off, and each is only kept in
production if the chronological backtest shows it helps):

* **Dynamic K** — a fighter's first bouts move their rating more
  (``k * (1 + new_fighter_boost * exp(-bouts / new_fighter_decay))``), since a
  newcomer's rating is mostly prior.
* **Finish multiplier** — a stoppage win is stronger evidence than a split
  decision; the update is scaled by method of victory.
* **Inactivity regression** — after a long layoff a rating is pulled toward the
  population mean before the next bout.

The system is a pure fold over a chronologically ordered sequence of bouts.
``rate`` returns, for every bout, the ratings each fighter held *before* it —
which is exactly what a leakage-free feature needs.
"""

from __future__ import annotations

import math
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from datetime import date

__all__ = ["EloConfig", "Bout", "RatedBout", "EloSystem", "expected_score"]

# Result of a bout from fighter A's point of view.
WIN_A, WIN_B, DRAW, NO_CONTEST = "a", "b", "draw", "nc"
_SCORE_A = {WIN_A: 1.0, WIN_B: 0.0, DRAW: 0.5}


def expected_score(rating_a: float, rating_b: float, scale: float = 400.0) -> float:
    """Probability that A beats B under the logistic Elo model."""
    return 1.0 / (1.0 + 10.0 ** ((rating_b - rating_a) / scale))


@dataclass(frozen=True)
class EloConfig:
    initial: float = 1500.0
    k: float = 40.0
    scale: float = 400.0
    # Extra K for newcomers: multiplier is 1 + boost * exp(-bouts_fought / decay).
    new_fighter_boost: float = 0.0
    new_fighter_decay: float = 4.0
    # Update multiplier by method of victory; methods not listed use 1.0.
    method_multipliers: Mapping[str, float] = field(default_factory=dict)
    # The winner's score by method of victory; methods not listed score 1.0 and
    # the loser gets the complement. A split decision at 0.6 says "barely won".
    outcome_scores: Mapping[str, float] = field(default_factory=dict)
    # Regress toward ``initial`` after a layoff: each full year beyond the grace
    # period removes this fraction of the distance from the mean.
    inactivity_grace_days: int = 365
    inactivity_regression_per_year: float = 0.0


@dataclass(frozen=True)
class Bout:
    bout_id: int | str
    day: date
    fighter_a: int | str
    fighter_b: int | str
    outcome: str  # 'a' | 'b' | 'draw' | 'nc'
    method: str | None = None


@dataclass(frozen=True)
class RatedBout:
    bout_id: int | str
    pre_a: float
    pre_b: float
    expected_a: float
    post_a: float
    post_b: float
    bouts_a: int  # bouts each fighter had in the system before this one
    bouts_b: int


class EloSystem:
    def __init__(self, config: EloConfig | None = None) -> None:
        self.config = config or EloConfig()
        self.ratings: dict[int | str, float] = {}
        self.bout_counts: dict[int | str, int] = {}
        self.last_fought: dict[int | str, date] = {}

    # ── queries ──────────────────────────────────────────────────────────────

    def rating(self, fighter: int | str, on: date | None = None) -> float:
        """Current rating, with inactivity regression applied as of ``on``."""
        raw = self.ratings.get(fighter, self.config.initial)
        if on is None:
            return raw
        return self._regressed(fighter, raw, on)

    def predict(self, fighter_a: int | str, fighter_b: int | str, on: date | None = None) -> float:
        return expected_score(self.rating(fighter_a, on), self.rating(fighter_b, on), self.config.scale)

    # ── updates ──────────────────────────────────────────────────────────────

    def rate(self, bouts: Iterable[Bout]) -> list[RatedBout]:
        """Fold over bouts, which must be in chronological order."""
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

    def update(self, bout: Bout, *, score_a: float | None = None) -> RatedBout:
        """Rate one bout. ``score_a`` (0..1), when given, replaces the score the
        result implies — it lets a caller rate *how* a bout went, not just who won."""
        cfg = self.config
        if bout.fighter_a == bout.fighter_b:
            raise ValueError(f"bout {bout.bout_id}: a fighter cannot fight themselves")
        if bout.outcome not in (WIN_A, WIN_B, DRAW, NO_CONTEST):
            raise ValueError(f"bout {bout.bout_id}: unknown outcome {bout.outcome!r}")

        pre_a = self.rating(bout.fighter_a, bout.day)
        pre_b = self.rating(bout.fighter_b, bout.day)
        n_a = self.bout_counts.get(bout.fighter_a, 0)
        n_b = self.bout_counts.get(bout.fighter_b, 0)
        expected_a = expected_score(pre_a, pre_b, cfg.scale)

        if bout.outcome == NO_CONTEST:
            # No evidence about relative skill, but the fighters were active.
            post_a, post_b = pre_a, pre_b
        else:
            if score_a is not None:
                if not 0 <= score_a <= 1:
                    raise ValueError(f"bout {bout.bout_id}: score_a must be in [0, 1]")
            elif bout.outcome != DRAW and bout.method and bout.method in cfg.outcome_scores:
                winner_score = cfg.outcome_scores[bout.method]
                score_a = winner_score if bout.outcome == WIN_A else 1 - winner_score
            else:
                score_a = _SCORE_A[bout.outcome]
            surprise = score_a - expected_a
            weight = cfg.method_multipliers.get(bout.method, 1.0) if bout.method else 1.0
            post_a = pre_a + self._k(n_a) * weight * surprise
            post_b = pre_b - self._k(n_b) * weight * surprise

        for fighter, post, n in ((bout.fighter_a, post_a, n_a), (bout.fighter_b, post_b, n_b)):
            self.ratings[fighter] = post
            self.bout_counts[fighter] = n + 1
            self.last_fought[fighter] = bout.day
        return RatedBout(bout.bout_id, pre_a, pre_b, expected_a, post_a, post_b, n_a, n_b)

    # ── internals ────────────────────────────────────────────────────────────

    def _k(self, bouts_fought: int) -> float:
        cfg = self.config
        if cfg.new_fighter_boost <= 0:
            return cfg.k
        return cfg.k * (1 + cfg.new_fighter_boost * math.exp(-bouts_fought / cfg.new_fighter_decay))

    def _regressed(self, fighter: int | str, raw: float, on: date) -> float:
        cfg = self.config
        last = self.last_fought.get(fighter)
        if last is None or cfg.inactivity_regression_per_year <= 0:
            return raw
        idle_years = max(0, (on - last).days - cfg.inactivity_grace_days) / 365.25
        if idle_years <= 0:
            return raw
        keep = (1 - cfg.inactivity_regression_per_year) ** idle_years
        return cfg.initial + (raw - cfg.initial) * keep
