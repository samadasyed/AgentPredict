"""Shared fixtures: a small synthetic league for the modeling tests.

The real database is not available to the test suite, so the leakage and
symmetry tests run on generated bouts. The generator gives every fighter a
latent skill that drives both results and statistics, so models have something
to learn, and it includes the awkward cases on purpose: several bouts per day,
a fighter appearing twice on one day, draws and no-contests, bouts without
statistics, and fighters with missing attributes.
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from datetime import date, timedelta

import numpy as np
import pytest

from agentpredict.modeling.dataset import BoutRow
from agentpredict.modeling.features import FighterAttributes

_DIVISIONS = ("Lightweight", "Welterweight", "Heavyweight", "Women's Strawweight", None)
_METHODS = ("KO/TKO", "SUB", "U-DEC", "S-DEC")


@dataclass
class League:
    bouts: list[BoutRow]
    attributes: dict[int, FighterAttributes]
    stats: dict[int, dict[int, np.ndarray]]


def make_league(n_fighters: int = 60, n_days: int = 150, per_day: int = 5, seed: int = 0) -> League:
    rng = np.random.default_rng(seed)
    skill = rng.normal(0, 1, n_fighters + 1)
    attributes = {}
    for fighter in range(1, n_fighters + 1):
        known = rng.random() > 0.15
        attributes[fighter] = FighterAttributes(
            date_of_birth=date(1985, 1, 1) + timedelta(days=int(rng.integers(0, 4000)))
            if known else None,
            height_in=float(rng.integers(64, 78)) if known else None,
            reach_in=float(rng.integers(64, 80)) if rng.random() > 0.3 else None,
            stance=str(rng.choice(["Orthodox", "Southpaw", "Switch"])) if known else None,
        )
    bouts, stats = [], {}
    day, fight_id = date(2015, 1, 3), 0
    for event_id in range(1, n_days + 1):
        day += timedelta(days=int(rng.integers(5, 12)))
        card = rng.permutation(np.arange(1, n_fighters + 1))[: 2 * per_day]
        pairs = [(int(card[2 * i]), int(card[2 * i + 1])) for i in range(per_day)]
        if event_id % 25 == 0:  # a one-night tournament: someone fights twice
            pairs.append((pairs[0][0], pairs[1][0]))
        for a, b in pairs:
            fight_id += 1
            p_a = 1 / (1 + np.exp(-(skill[a] - skill[b])))
            roll = rng.random()
            outcome = "draw" if roll < 0.02 else "nc" if roll < 0.04 else (
                "a" if rng.random() < p_a else "b")
            rounds = 5 if rng.random() < 0.1 else 3
            duration = int(rng.integers(30, rounds * 300))
            bouts.append(BoutRow(
                fight_id=fight_id, event_id=event_id, day=day, fighter_a=a, fighter_b=b,
                outcome=outcome, method=str(rng.choice(_METHODS)) if outcome in "ab" else None,
                weight_class=_DIVISIONS[int(rng.integers(0, len(_DIVISIONS)))],
                gender="M", is_title_fight=rounds == 5 and rng.random() < 0.5,
                scheduled_rounds=rounds, end_round=1 + duration // 300, duration_s=duration,
            ))
            if rng.random() > 0.03:
                stats[fight_id] = {
                    a: _totals(rng, skill[a] - skill[b], duration),
                    b: _totals(rng, skill[b] - skill[a], duration),
                }
    return League(bouts, attributes, stats)


def _totals(rng, edge: float, duration: int) -> np.ndarray:
    minutes = duration / 60
    sig_a = int(rng.poisson(8 * minutes)) + 1
    sig_l = int(rng.binomial(sig_a, 1 / (1 + np.exp(-(edge * 0.3 - 0.2)))))
    td_a = int(rng.poisson(0.3 * minutes))
    td_l = int(rng.binomial(td_a, 0.4))
    head = int(sig_l * 0.6)
    tracked = 1.0 if rng.random() > 0.05 else 0.0
    return np.array([
        sig_l, sig_a, int(rng.poisson(0.03 * minutes)), td_l, td_a, int(rng.poisson(0.05 * minutes)),
        int(rng.integers(0, max(duration // 3, 1))), tracked,
        head, int(sig_l * 0.2), sig_l - head - int(sig_l * 0.2),
        int(sig_l * 0.7), int(sig_l * 0.1), sig_l - int(sig_l * 0.7) - int(sig_l * 0.1),
    ], dtype=float)


def swap_corners(bout: BoutRow) -> BoutRow:
    """The same bout described with the fighters listed the other way round."""
    return replace(bout, fighter_a=bout.fighter_b, fighter_b=bout.fighter_a,
                   outcome={"a": "b", "b": "a"}.get(bout.outcome, bout.outcome))


@pytest.fixture(scope="session")
def league() -> League:
    return make_league()


@pytest.fixture(scope="session")
def league_factory():
    return make_league


@pytest.fixture(scope="session")
def corner_swapper():
    return swap_corners
