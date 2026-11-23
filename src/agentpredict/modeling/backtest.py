"""Expanding-window walk-forward backtest.

Time is cut into consecutive folds. For each fold every model is re-fitted on
the decisive bouts dated **strictly before** the fold starts and then
forecasts the bouts inside the fold; nothing dated inside or after a fold can
influence its forecasts. (The features themselves are already as-of — see
:mod:`agentpredict.modeling.features` — so between refits the model's inputs
keep updating after every event even though its coefficients do not.)

Second-level models (a calibration slope, a stack) are fitted the same way one
level up: for a fold they see only the first-level *out-of-sample* forecasts
of earlier folds, never in-sample fits and never the fold itself.

The result is one out-of-sample forecast per bout per model, which is what
every table in ``docs/EXPERIMENTS.md`` is computed from and what
``backtest_forecasts`` stores.
"""

from __future__ import annotations

import sqlite3
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from datetime import date, timedelta

import numpy as np

from agentpredict.modeling.features import FeatureTable
from agentpredict.modeling.models import LogitBlend, Model, sigmoid

__all__ = ["Fold", "make_folds", "Forecasts", "walk_forward", "store_forecasts"]


@dataclass(frozen=True)
class Fold:
    start: date   # models are trained on bouts before this date …
    end: date     # … and forecast bouts in [start, end)


def make_folds(first: date, last: date, *, months: int = 12) -> list[Fold]:
    """Consecutive folds of ``months`` covering [first, last]."""
    folds, start = [], first
    while start <= last:
        index = start.year * 12 + start.month - 1 + months
        end = date(index // 12, index % 12 + 1, 1)
        folds.append(Fold(start, end))
        start = end
    return folds


@dataclass
class Forecasts:
    """Out-of-sample log-odds per model, aligned with the feature table's rows.

    ``logit[m][i]`` is NaN where model ``m`` made no forecast for bout ``i``
    (before the first fold, or before a second-level model had enough history).
    ``trained_through[i]`` is the last date whose bouts could have informed
    bout ``i``'s forecasts: the day before its fold began.
    """

    table: FeatureTable
    logit: dict[str, np.ndarray] = field(default_factory=dict)
    trained_through: np.ndarray | None = None
    blend_weights: dict[str, list[tuple[date, tuple[float, ...]]]] = field(default_factory=dict)

    def prob(self, model: str) -> np.ndarray:
        return sigmoid(self.logit[model])


def walk_forward(
    table: FeatureTable,
    models: Mapping[str, Model],
    folds: Sequence[Fold],
    *,
    blends: Mapping[str, Sequence[str]] | None = None,
    train_from: date | None = None,
    min_blend_rows: int = 400,
) -> Forecasts:
    """Run every model over every fold.

    ``blends`` maps a second-level model's name to the first-level models whose
    out-of-sample log-odds it combines (one member = a calibration slope).
    ``train_from`` drops bouts before that date from first-level training.
    """
    days = table.days
    decisive = table.decisive
    y = table.y
    n = len(table)
    out = Forecasts(table, {name: np.full(n, np.nan) for name in [*models, *(blends or {})]},
                    np.full(n, None, dtype=object))
    floor = np.datetime64(train_from or date.min, "D")

    for fold in folds:
        start, end = np.datetime64(fold.start, "D"), np.datetime64(fold.end, "D")
        test = np.flatnonzero((days >= start) & (days < end))
        if len(test) == 0:
            continue
        train = np.flatnonzero((days < start) & (days >= floor) & decisive)
        if len(train) == 0:
            continue
        out.trained_through[test] = fold.start - timedelta(days=1)
        for name, model in models.items():
            model.fit(table, train)
            out.logit[name][test] = model.predict_logit(table, test)

        for name, members in (blends or {}).items():
            stacked = np.column_stack([out.logit[m] for m in members])
            seen = np.flatnonzero((days < start) & decisive & ~np.isnan(stacked).any(axis=1))
            if len(seen) < min_blend_rows:
                continue
            blend = LogitBlend()
            blend.fit(stacked[seen], y[seen])
            out.logit[name][test] = blend.predict_logit(stacked[test])
            out.blend_weights.setdefault(name, []).append(
                (fold.start, tuple(float(w) for w in blend.weights_)))
    return out


def store_forecasts(conn: sqlite3.Connection, forecasts: Forecasts, models: Sequence[str],
                    *, market: Mapping[int, float] | None = None) -> int:
    """Replace ``backtest_forecasts`` with these models' forecasts (and the market's).

    Probabilities are clipped to [0.001, 0.999] only to satisfy the table's
    open-interval check; no model here comes close to those bounds.
    """
    rows = []
    for name in models:
        prob = forecasts.prob(name)
        for i, bout in enumerate(forecasts.table.bouts):
            if not np.isnan(prob[i]):
                rows.append((bout.fight_id, name, float(np.clip(prob[i], 0.001, 0.999)),
                             forecasts.trained_through[i].isoformat()))
    known = {bout.fight_id for bout in forecasts.table.bouts}
    for fight_id, prob in sorted((market or {}).items()):
        if fight_id in known:
            rows.append((fight_id, "market/close", float(prob), None))
    with conn:
        conn.execute("DELETE FROM backtest_forecasts")
        conn.executemany(
            "INSERT INTO backtest_forecasts (fight_id, model, prob_a, trained_through) "
            "VALUES (?, ?, ?, ?)", rows)
    return len(rows)
