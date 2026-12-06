"""Turning out-of-sample forecasts into the tables we publish.

Everything here works on a *scored frame*: one row per decisive bout with the
outcome, a few descriptive columns, and one probability column per forecaster
(``p_<name>``; the market is just another forecaster, ``p_market``, missing
where we hold no price). All intervals are 95% event-clustered bootstrap.

A comparison between two forecasters is always made on the bouts where both
have a forecast, and reported as a paired difference — never by putting two
numbers from different sets of bouts side by side.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence

import numpy as np
import pandas as pd

from agentpredict.evaluation import metrics
from agentpredict.evaluation.bootstrap import Interval, cluster_bootstrap, paired_difference
from agentpredict.modeling.backtest import Forecasts
from agentpredict.modeling.features import FIGHTER_FEATURES
from agentpredict.modeling.models import fit_logistic, logit, sigmoid

__all__ = [
    "scored_frame",
    "add_baselines",
    "metric_table",
    "versus",
    "breakdown",
    "blend_test",
    "favourite_bucket",
    "format_interval",
]

_LOG_BOUTS = FIGHTER_FEATURES.index("log_bouts")
_AGE = FIGHTER_FEATURES.index("age")


def scored_frame(forecasts: Forecasts, market: Mapping[int, float] | None = None) -> pd.DataFrame:
    """One row per decisive bout: outcome, descriptors, and every forecaster's P(A wins)."""
    table = forecasts.table
    bouts = table.bouts
    frame = pd.DataFrame({
        "fight_id": [b.fight_id for b in bouts],
        "event_id": [b.event_id for b in bouts],
        "day": pd.to_datetime([b.day for b in bouts]),
        "y": table.y,
        "weight_class": [b.weight_class or "Unknown" for b in bouts],
        "gender": [b.gender or "M" for b in bouts],
        "title": [b.is_title_fight for b in bouts],
        "five_rounds": [b.scheduled_rounds == 5 for b in bouts],
        "bouts_a": np.rint(np.expm1(table.fighter_a[:, _LOG_BOUTS])).astype(int),
        "bouts_b": np.rint(np.expm1(table.fighter_b[:, _LOG_BOUTS])).astype(int),
        "age_a": table.fighter_a[:, _AGE],
        "age_b": table.fighter_b[:, _AGE],
    })
    frame["year"] = frame["day"].dt.year
    for name in forecasts.logit:
        frame[f"p_{name}"] = forecasts.prob(name)
    if market is not None:
        frame["p_market"] = frame["fight_id"].map(market)
    return frame[table.decisive].reset_index(drop=True)


def add_baselines(frame: pd.DataFrame) -> pd.DataFrame:
    """Naive forecasters, each using only what was known before the bout.

    * ``coin``     — 0.5 for everyone.
    * ``corner``   — always fighter A (the red corner), at A's win rate over
                     the previous 400 decisive bouts. Not a model: listing
                     order is the promoter's opinion, and before 2010 our
                     source lists the winner first, so it is only meaningful
                     on bouts from 2012 on.
    * ``younger``  — the younger fighter at 55%; 50% where an age is unknown.
    * ``veteran``  — the fighter with more UFC bouts at 55%; 50% on ties.
    """
    out = frame.copy()
    out["p_coin"] = 0.5
    rate = out["y"].shift(1).rolling(400, min_periods=200).mean()
    out["p_corner"] = rate.clip(0.5, 0.99).fillna(0.5)
    age_gap = (out["age_b"] - out["age_a"]).fillna(0.0)
    out["p_younger"] = 0.5 + 0.05 * np.sign(age_gap)
    out["p_veteran"] = 0.5 + 0.05 * np.sign(out["bouts_a"] - out["bouts_b"])
    return out


# ── headline metrics ─────────────────────────────────────────────────────────


def _indexed(statistic, y: np.ndarray, p: np.ndarray):
    """Adapt a (y, p) statistic to the bootstrap's per-item interface."""
    def run(index: np.ndarray) -> float:
        rows = index.astype(int)
        return statistic(y[rows], p[rows])
    return run


def metric_table(frame: pd.DataFrame, models: Sequence[str], *, n_resamples: int = 2000,
                 seed: int = 0) -> pd.DataFrame:
    """Each forecaster on the bouts where it has a forecast, with intervals."""
    records = []
    for name in models:
        sub = frame[frame[f"p_{name}"].notna()] if f"p_{name}" in frame else frame.iloc[:0]
        if sub.empty:
            continue
        y, p, events = sub["y"].to_numpy(), sub[f"p_{name}"].to_numpy(), sub["event_id"].to_numpy()
        index = np.arange(len(y), dtype=float)
        record = {"model": name, "n": len(y), "events": len(np.unique(events))}
        per_item = {
            "log_loss": metrics.per_forecast_log_loss(y, p),
            "brier": metrics.per_forecast_brier(y, p),
            "accuracy": np.where(p == 0.5, 0.5, ((p > 0.5) == (y == 1)).astype(float)),
        }
        for key, scores in per_item.items():
            record[key] = cluster_bootstrap(scores, events, n_resamples=n_resamples, seed=seed)
        record["ece"] = cluster_bootstrap(
            index, events, statistic=_indexed(metrics.expected_calibration_error, y, p),
            n_resamples=n_resamples // 2, seed=seed)
        if np.ptp(p) > 0:
            record["slope"] = cluster_bootstrap(
                index, events, n_resamples=n_resamples // 4, seed=seed,
                statistic=_indexed(lambda a, b: metrics.calibration_slope_intercept(a, b)[0], y, p))
        records.append(record)
    return pd.DataFrame.from_records(records).set_index("model")


def versus(frame: pd.DataFrame, model: str, reference: str, *, n_resamples: int = 2000,
           seed: int = 0) -> dict:
    """Paired comparison on the bouts both forecasters cover (negative = model better)."""
    sub = frame[frame[f"p_{model}"].notna() & frame[f"p_{reference}"].notna()]
    y, events = sub["y"].to_numpy(), sub["event_id"].to_numpy()
    p, q = sub[f"p_{model}"].to_numpy(), sub[f"p_{reference}"].to_numpy()

    def accuracy_items(prob):
        return np.where(prob == 0.5, 0.5, ((prob > 0.5) == (y == 1)).astype(float))

    return {
        "model": model, "reference": reference, "n": len(y),
        "log_loss": metrics.log_loss(y, p), "reference_log_loss": metrics.log_loss(y, q),
        "d_log_loss": paired_difference(
            metrics.per_forecast_log_loss(y, p), metrics.per_forecast_log_loss(y, q), events,
            n_resamples=n_resamples, seed=seed),
        "d_brier": paired_difference(
            metrics.per_forecast_brier(y, p), metrics.per_forecast_brier(y, q), events,
            n_resamples=n_resamples, seed=seed),
        "d_accuracy": paired_difference(accuracy_items(p), accuracy_items(q), events,
                                        n_resamples=n_resamples, seed=seed),
    }


# ── breakdowns ───────────────────────────────────────────────────────────────


def favourite_bucket(p: pd.Series) -> pd.Series:
    """How lopsided a forecaster thinks the bout is: its favourite's probability, binned."""
    confidence = np.maximum(p, 1 - p)
    return pd.cut(confidence, [0.5, 0.55, 0.6, 0.65, 0.7, 0.8, 1.0], include_lowest=True,
                  labels=["50-55%", "55-60%", "60-65%", "65-70%", "70-80%", "80%+"])


def breakdown(frame: pd.DataFrame, by: pd.Series | str, model: str, reference: str | None = None,
              *, n_resamples: int = 1000, min_n: int = 30) -> pd.DataFrame:
    """Per-group scores for ``model`` and its paired gap to ``reference``.

    Only bouts where both have a forecast are used, so the two columns are
    directly comparable inside every row.
    """
    keep = frame[f"p_{model}"].notna()
    if reference:
        keep &= frame[f"p_{reference}"].notna()
    sub = frame[keep]
    groups = sub[by] if isinstance(by, str) else by[keep]
    records = []
    for key, part in sub.groupby(groups, observed=True):
        if len(part) < min_n:
            continue
        y, p = part["y"].to_numpy(), part[f"p_{model}"].to_numpy()
        fav_won = np.where(p >= 0.5, y, 1 - y)
        record = {
            "group": key, "n": len(part),
            "log_loss": metrics.log_loss(y, p),
            "accuracy": metrics.accuracy(y, p),
            "mean_confidence": float(np.maximum(p, 1 - p).mean()),
            "favourite_won": float(fav_won.mean()),
        }
        if reference:
            q = part[f"p_{reference}"].to_numpy()
            record["reference_log_loss"] = metrics.log_loss(y, q)
            record["reference_accuracy"] = metrics.accuracy(y, q)
            record["d_log_loss"] = paired_difference(
                metrics.per_forecast_log_loss(y, p), metrics.per_forecast_log_loss(y, q),
                part["event_id"].to_numpy(), n_resamples=n_resamples)
        records.append(record)
    return pd.DataFrame.from_records(records).set_index("group")


# ── does the model know anything the market does not? ────────────────────────


def blend_test(frame: pd.DataFrame, model: str, *, market: str = "market",
               first_year: int | None = None, min_train: int = 500) -> pd.DataFrame:
    """Walk-forward logistic blends of the market with the model.

    For each calendar year, weights are fitted on all earlier bouts that have
    both forecasts and applied to that year. Three forecasters are added:

    * ``p_market_recal`` — slope·logit(market): the market with its own
      favourite–longshot tilt corrected. This is the control: a blend must
      beat *this*, not the raw market, to show the model adds information.
    * ``p_blend``        — w_market·logit(market) + w_model·logit(model).
    * ``w_market`` / ``w_model`` — the weights used for each row.
    """
    out = frame[frame[f"p_{model}"].notna() & frame[f"p_{market}"].notna()].copy()
    z_market, z_model = logit(out[f"p_{market}"].to_numpy()), logit(out[f"p_{model}"].to_numpy())
    y, years = out["y"].to_numpy(), out["year"].to_numpy()
    recal, blend = np.full(len(out), np.nan), np.full(len(out), np.nan)
    w_market, w_model = np.full(len(out), np.nan), np.full(len(out), np.nan)
    for year in sorted(set(years)):
        train, test = years < year, years == year
        if train.sum() < min_train or (first_year and year < first_year):
            continue
        slope = fit_logistic(z_market[train, None], y[train])
        weights = fit_logistic(np.column_stack([z_market[train], z_model[train]]), y[train])
        recal[test] = sigmoid(slope[0] * z_market[test])
        blend[test] = sigmoid(weights[0] * z_market[test] + weights[1] * z_model[test])
        w_market[test], w_model[test] = weights
    out["p_market_recal"], out["p_blend"] = recal, blend
    out["w_market"], out["w_model"] = w_market, w_model
    return out[~np.isnan(blend)]


# ── formatting ───────────────────────────────────────────────────────────────


def format_interval(value: Interval | float, digits: int = 4, *, signed: bool = False) -> str:
    """``0.6412 (0.6330–0.6494)``; differences get an explicit sign."""
    sign = "+" if signed else ""
    if isinstance(value, Interval):
        return (f"{value.estimate:{sign}.{digits}f} "
                f"({value.lower:{sign}.{digits}f} to {value.upper:{sign}.{digits}f})")
    return f"{value:{sign}.{digits}f}"
