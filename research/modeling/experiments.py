"""Reproduces every table in docs/EXPERIMENTS.md from E-002 on.

    AP_DATA_DIR=... uv run python research/modeling/experiments.py <experiment> [--blind]

Experiments: market, ratings, performance, families, settings, models,
uncertainty, method, leakage, report.

Protocol. Without ``--blind`` the script loads **only bouts before
2025-01-01** — the later bouts are not in memory, so no choice made with it
can have seen them. ``--blind`` is accepted by ``report`` alone (and by
``leakage``, which scores nothing) and loads
bouts through ``lineup.BLIND_THROUGH``; it was run once, after the production
model and every comparison model had been frozen in
``agentpredict.modeling.lineup`` (and the method model in
``agentpredict.modeling.method``).
"""

from __future__ import annotations

import argparse
import math
import sys
from dataclasses import replace
from datetime import date, timedelta
from itertools import groupby

import numpy as np
import pandas as pd

from agentpredict import db, odds
from agentpredict.config import load_settings
from agentpredict.evaluation import metrics, report
from agentpredict.evaluation.bootstrap import cluster_bootstrap, paired_difference
from agentpredict.ingest import kaggle_odds
from agentpredict.modeling import features as F
from agentpredict.modeling import lineup
from agentpredict.modeling.backtest import make_folds, walk_forward
from agentpredict.modeling.dataset import load_bouts
from agentpredict.modeling.method import (
    BOUT_FEATURES,
    LOSER_FEATURES,
    METHODS,
    WINNER_FEATURES,
    MethodModel,
    method_classes,
    outcome_probabilities,
)
from agentpredict.modeling.models import GbmModel, LogisticModel, fit_logistic, sigmoid
from agentpredict.ratings.elo import Bout, EloConfig, EloSystem
from agentpredict.ratings.glicko import GlickoConfig, GlickoSystem

pd.set_option("display.width", 250, "display.max_columns", 30, "display.max_rows", 200)

FAMILIES = {
    "ratings": ["d_elo", "d_glicko", "d_glicko_rd"],
    "performance rating": ["d_perf"],
    "experience": ["d_log_bouts", "d_debut", "d_log_minutes", "d_log_five_round_bouts",
                   "d_log_title_bouts", "d_years_in_ufc"],
    "record": ["d_win_rate", "d_ko_win_rate", "d_sub_win_rate", "d_dec_win_rate",
               "d_ko_loss_rate", "d_sub_loss_rate", "d_dec_loss_rate", "d_ko_losses",
               "d_last_was_ko_loss"],
    "form": ["d_streak", "d_form", "d_last_result"],
    "layoff": ["d_log_layoff", "d_long_layoff"],
    "age": ["d_age", "d_age_sq", "d_age_over_34"],
    "reach/height": ["d_reach", "d_height"],
    "stance": ["d_southpaw", "d_switch"],
    "weight change": ["d_moved_up", "d_moved_down"],
    "schedule strength": ["d_opp_elo_mean", "d_beaten_elo_mean"],
    "career rates": [n for n in F.DIFF_FEATURES if n.startswith("d_c_")],
    "recent rates": [n for n in F.DIFF_FEATURES if n.startswith("d_w_")],
    "opponent-adjusted rates": [n for n in F.DIFF_FEATURES if n.startswith("d_a_")],
    "interactions": [n for n in F.DIFF_FEATURES if n.startswith("x_")],
}
assert sum(len(v) for v in FAMILIES.values()) == len(F.DIFF_FEATURES)


class Data:
    """Bouts, attributes, statistics and market prices up to a hard cut-off."""

    def __init__(self, blind: bool) -> None:
        conn = db.connect(load_settings().db_path, read_only=True)
        self.blind = blind
        until = lineup.BLIND_THROUGH + timedelta(days=1) if blind else lineup.BLIND_FROM
        self.bouts = load_bouts(conn, until=until)
        self.attributes = F.load_fighter_attributes(conn)
        self.stats = F.load_fight_stats(conn)
        self.conn = conn
        self.market = kaggle_odds.market_probabilities(conn)
        last = self.bouts[-1].day
        self.folds = make_folds(lineup.FIRST_FOLD, last, months=lineup.REFIT_MONTHS)
        self.days = np.array([b.day for b in self.bouts], dtype="datetime64[D]")
        self.y = np.array([1.0 if b.outcome == "a" else 0.0 for b in self.bouts])
        self.events = np.array([b.event_id for b in self.bouts])
        decisive = np.array([b.decisive for b in self.bouts])
        self.scored = decisive & (self.days >= np.datetime64(lineup.SCORE_FROM))
        print(f"# loaded {len(self.bouts)} bouts through {last} "
              f"({'INCLUDING the blind window' if blind else 'development window only'}); "
              f"{int(self.scored.sum())} decisive bouts from {lineup.SCORE_FROM}\n")

    def table(self, config: F.FeatureConfig | None = None) -> F.FeatureTable:
        return F.build_feature_table(self.bouts, self.attributes, self.stats, config)

    def line(self, name: str, p: np.ndarray, ref: np.ndarray | None = None) -> None:
        m = self.scored
        s = metrics.summarize(self.y[m], p[m])
        text = (f"| {name} | {s['log_loss']:.4f} | {s['brier']:.4f} | {s['accuracy']:.4f} | "
                f"{s['calibration_slope']:.2f} |")
        if ref is not None:
            d = paired_difference(metrics.per_forecast_log_loss(self.y[m], p[m]),
                                  metrics.per_forecast_log_loss(self.y[m], ref[m]),
                                  self.events[m], n_resamples=1000)
            text += f" {report.format_interval(d, signed=True)} |"
        print(text, flush=True)


def _lr(data: Data, table, features, l2=lineup.PRODUCTION_L2, **kw) -> np.ndarray:
    out = walk_forward(table, {"m": LogisticModel(tuple(features), l2=l2, **kw)}, data.folds)
    return out.prob("m")


# ── E-002: the market ────────────────────────────────────────────────────────


def cmd_market(data: Data) -> None:
    frame = pd.DataFrame({"fight_id": [b.fight_id for b in data.bouts], "y": data.y,
                          "event_id": data.events, "year": [b.day.year for b in data.bouts],
                          "decisive": [b.decisive for b in data.bouts]})
    rows = data.conn.execute(
        "SELECT fight_id, odds_a, odds_b FROM historical_moneylines").fetchall()
    prices = pd.DataFrame(rows, columns=["fight_id", "odds_a", "odds_b"])
    prices["qa"] = prices["odds_a"].map(odds.american_to_implied)
    prices["qb"] = prices["odds_b"].map(odds.american_to_implied)
    prices["booksum"] = prices["qa"] + prices["qb"]
    ok = prices["booksum"].between(kaggle_odds.MIN_BOOKSUM, kaggle_odds.MAX_BOOKSUM)
    print(f"priced rows {len(prices)}, plausible book sum {int(ok.sum())}, dropped "
          f"{int((~ok).sum())}; median book sum {prices.loc[ok, 'booksum'].median():.4f}")
    for method in ("proportional", "shin", "power"):
        prices[method] = [odds.devig(a, b, method)[0] if good else np.nan
                          for a, b, good in zip(prices["qa"], prices["qb"], ok, strict=True)]
    frame = frame.merge(prices, on="fight_id", how="inner")
    frame = frame[frame["decisive"] & frame["power"].notna()]
    print(f"decisive bouts with a usable price: {len(frame)} "
          f"({frame['year'].min()}–{frame['year'].max()})\n")
    scored = frame[frame["year"] >= lineup.SCORE_FROM.year]
    print("| De-vig method | n | Log loss | Brier | Accuracy | Calib. slope | Δ log loss vs proportional |")
    print("|---|---|---|---|---|---|---|")
    base = metrics.per_forecast_log_loss(scored["y"], scored["proportional"])
    for method in ("proportional", "shin", "power"):
        s = metrics.summarize(scored["y"].to_numpy(), scored[method].to_numpy())
        d = paired_difference(metrics.per_forecast_log_loss(scored["y"], scored[method]), base,
                              scored["event_id"].to_numpy())
        print(f"| {method} | {len(scored)} | {s['log_loss']:.4f} | {s['brier']:.4f} | "
              f"{s['accuracy']:.4f} | {s['calibration_slope']:.3f} | "
              f"{report.format_interval(d, signed=True)} |")
    print("\n| Year | n | Favourite won | Log loss (power) | Brier |")
    print("|---|---|---|---|---|")
    for year, part in frame.groupby("year"):
        y, p = part["y"].to_numpy(), part["power"].to_numpy()
        print(f"| {year} | {len(part)} | {metrics.accuracy(y, p):.3f} | "
              f"{metrics.log_loss(y, p):.4f} | {metrics.brier_score(y, p):.4f} |")
    y, p = scored["y"].to_numpy(), scored["power"].to_numpy()
    print("\nCalibration of the power-method price (favourite view):")
    for b in metrics.calibration_bins(y, p, n_bins=10):
        print(f"  {b.lower:.2f}–{b.upper:.2f}  n={b.count:5d}  implied {b.mean_forecast:.3f}  "
              f"won {b.observed_rate:.3f}")


# ── E-003: rating systems ────────────────────────────────────────────────────


def _rate(data: Data, system, predict) -> np.ndarray:
    probs = []
    for _, group in groupby(data.bouts, key=lambda b: b.day):
        todays = list(group)
        probs.extend(predict(system, b) for b in todays)
        for b in todays:
            system.update(Bout(b.fight_id, b.day, b.fighter_a, b.fighter_b, b.outcome, b.method))
    return np.array(probs)


def cmd_ratings(data: Data) -> None:
    def predict(system, b):
        return system.predict(b.fighter_a, b.fighter_b, b.day)

    fm = F.DECISION_SCORES
    print("| Rating system | Log loss | Brier | Accuracy | Calib. slope |\n|---|---|---|---|---|")
    grid = [("Elo K=40 (E-001 style)", EloConfig(k=40))]
    grid += [(f"Elo K={k}, newcomer boost {boost}", EloConfig(k=k, new_fighter_boost=boost))
             for k in (32, 48, 64) for boost in (0.0, 1.0, 2.0)]
    grid += [("Elo K=48 boost 1, finishes ×1.4", EloConfig(
        k=48, new_fighter_boost=1.0, method_multipliers={"KO/TKO": 1.4, "SUB": 1.4}))]
    grid += [(f"Elo K={k} boost {boost}, fractional decisions",
              EloConfig(k=k, new_fighter_boost=boost, outcome_scores=fm))
             for k, boost in ((48, 1.0), (56, 1.0), (64, 1.0), (56, 2.0))]
    grid += [(f"Elo K={k} boost 1, fractional decisions, layoff regression {reg}",
              EloConfig(k=k, new_fighter_boost=1.0, outcome_scores=fm,
                        inactivity_regression_per_year=reg))
             for k in (48, 56, 64) for reg in (0.2,)]
    for name, cfg in grid:
        data.line(name, _rate(data, EloSystem(cfg), predict))
    for rd in (160, 200, 250):
        for drift in (0.0, 4.0):
            for scores in ({}, fm):
                cfg = GlickoConfig(initial_rd=rd, drift_per_day=drift, outcome_scores=scores)
                tag = ", fractional decisions" if scores else ""
                data.line(f"Glicko RD₀={rd}, drift {drift}/day{tag}",
                          _rate(data, GlickoSystem(cfg), predict))


# ── the performance score's frozen weights ───────────────────────────────────


def cmd_performance(data: Data) -> None:
    """Refit the in-fight dominance weights on bouts before 2010 and compare."""
    x, y, days = [], [], []
    for b in data.bouts:
        st = data.stats.get(b.fight_id)
        if not b.decisive or not st or b.fighter_a not in st or b.fighter_b not in st:
            continue
        x.append(F.performance_differentials(st[b.fighter_a], st[b.fighter_b], b.duration_s))
        y.append(1.0 if b.outcome == "a" else 0.0)
        days.append(b.day)
    x, y = np.array(x), np.array(y)
    early = np.array(days) < date(2010, 1, 1)
    # Before 2010 the source lists the winner first, so fit both orientations.
    w = fit_logistic(np.vstack([x[early], -x[early]]), np.concatenate([y[early], 1 - y[early]]),
                     l2=1.0)
    print(f"bouts before 2010 with statistics: {int(early.sum())}")
    print("fitted weights :", np.round(w, 2))
    print("frozen weights :", F._PERFORMANCE_WEIGHTS)
    p = sigmoid(x[~early] @ F._PERFORMANCE_WEIGHTS)
    print(f"describing {int((~early).sum())} later results from their own statistics: "
          f"accuracy {metrics.accuracy(y[~early], p):.3f}, log loss "
          f"{metrics.log_loss(y[~early], p):.3f} (in-fight description, not a forecast)")

    def perf_only(k, share):
        cfg = replace(F.FeatureConfig(), perf=replace(F.FeatureConfig().perf, k=k),
                      perf_result_weight=share)
        table = data.table(cfg)
        return sigmoid(math.log(10) / 400 * table.diff_columns(["d_perf"])[:, 0])

    print("\n| Performance rating as a forecaster | Log loss | Brier | Accuracy | Calib. slope |")
    print("|---|---|---|---|---|")
    for k in (56.0, 80.0, 110.0):
        for share in (1.0, 0.6, 0.3, 0.0):
            data.line(f"K={k:.0f}, result share {share}", perf_only(k, share))


# ── E-004: which feature families earn their place ───────────────────────────


def cmd_families(data: Data) -> None:
    table = data.table()
    everything = list(F.DIFF_FEATURES)
    header = "| Inputs | Log loss | Brier | Accuracy | Calib. slope |"
    print("Ridge strength, all 97 inputs\n" + header + "\n|---|---|---|---|---|")
    for l2 in (3, 10, 30, 100, 300, 1000):
        data.line(f"all inputs, l2={l2}", _lr(data, table, everything, l2))
    full = _lr(data, table, everything, 300)
    print("\nEach family alone (l2=100)\n" + header + "\n|---|---|---|---|---|")
    for name, feats in FAMILIES.items():
        data.line(f"only {name} ({len(feats)})", _lr(data, table, feats))
    print("\nLeave one family out (reference: all inputs, l2=300)")
    print(header + " Δ log loss vs all (95% CI) |\n|---|---|---|---|---|---|")
    for name, feats in FAMILIES.items():
        kept = [f for f in everything if f not in feats]
        data.line(f"without {name}", _lr(data, table, kept, 300), ref=full)
    print("\nCompact sets (reference: all inputs, l2=300)")
    print(header + " Δ log loss vs all (95% CI) |\n|---|---|---|---|---|---|")
    core = (FAMILIES["ratings"] + FAMILIES["performance rating"] + FAMILIES["experience"]
            + FAMILIES["age"] + FAMILIES["reach/height"])
    mirrored = [n.replace("d_w_", "") for n in lineup.PRODUCTION_FEATURES if n.startswith("d_w_")]
    sets = {
        "core + career rates + interactions (41)":
            core + FAMILIES["career rates"] + FAMILIES["interactions"],
        "core + recent rates + interactions (41)":
            core + FAMILIES["recent rates"] + FAMILIES["interactions"],
        "core + opponent-adjusted rates + interactions (33)":
            core + FAMILIES["opponent-adjusted rates"] + FAMILIES["interactions"],
        "core + recent rates (37)": core + FAMILIES["recent rates"],
        "PRODUCTION: core + 14 recent rates (29)": list(lineup.PRODUCTION_FEATURES),
        "production with career instead of recent rates (29)":
            core + [f"d_c_{n}" for n in mirrored],
        "production with opponent-adjusted instead of recent rates (29)":
            core + [f"d_a_{n}" for n in mirrored],
    }
    for name, feats in sets.items():
        data.line(name, _lr(data, table, feats), ref=full)
    production = _lr(data, table, lineup.PRODUCTION_FEATURES)
    print("\nDrop one input from the production set (reference: production)")
    print(header + " Δ log loss vs production (95% CI) |\n|---|---|---|---|---|---|")
    for feature in lineup.PRODUCTION_FEATURES:
        kept = [f for f in lineup.PRODUCTION_FEATURES if f != feature]
        data.line(f"without {feature}", _lr(data, table, kept), ref=production)


# ── E-005: settings that turned out not to matter ────────────────────────────


def cmd_settings(data: Data) -> None:
    base = F.FeatureConfig()
    table = data.table()
    feats = lineup.PRODUCTION_FEATURES
    ref = _lr(data, table, feats)
    print("| Variant of the production model | Log loss | Brier | Accuracy | Calib. slope | "
          "Δ log loss vs production (95% CI) |\n|---|---|---|---|---|---|")
    data.line("production (l2=100, prior 3 bouts, half-life 2y, yearly refit)", ref)
    for l2 in (30.0, 300.0):
        data.line(f"l2={l2:.0f}", _lr(data, table, feats, l2), ref=ref)
    for prior in (1.0, 8.0):
        data.line(f"shrinkage prior worth {prior:.0f} bouts",
                  _lr(data, data.table(replace(base, prior_fights=prior)), feats), ref=ref)
    for half_life in (365.0, 1460.0):
        data.line(f"recent-rate half-life {half_life / 365:.0f}y",
                  _lr(data, data.table(replace(base, ew_half_life_days=half_life)), feats), ref=ref)
    for weight in (0.25, 0.5, 1.0):
        data.line(f"training labels softened {weight:.2f} toward performance score",
                  _lr(data, table, feats, performance_weight=weight), ref=ref)
    for years in (4.0, 8.0):
        data.line(f"training bouts down-weighted, half-life {years:.0f}y",
                  _lr(data, table, feats, half_life_years=years), ref=ref)
    for start in (date(2001, 1, 1), date(2005, 1, 1)):
        out = walk_forward(table, {"m": lineup.production_model()}, data.folds, train_from=start)
        data.line(f"train only on bouts from {start.year}", out.prob("m"), ref=ref)
    for months in (3, 6):
        folds = make_folds(lineup.FIRST_FOLD, data.bouts[-1].day, months=months)
        out = walk_forward(table, {"m": lineup.production_model()}, folds)
        data.line(f"refit every {months} months", out.prob("m"), ref=ref)


# ── E-005: model classes, calibration, stacking ──────────────────────────────


def cmd_models(data: Data) -> None:
    table = data.table()
    models = lineup.headline_models()
    everything = tuple(F.DIFF_FEATURES)
    models.update({
        "logistic, all 97 inputs (l2=300)": LogisticModel(everything, l2=300.0),
        "gbm: 600 stumps-of-2, lr 0.015": GbmModel(
            everything, F.CONTEXT_FEATURES, n_trees=600,
            params={"learning_rate": 0.015, "max_depth": 2, "num_leaves": 4}),
        "gbm: 500 trees depth 4": GbmModel(
            everything, F.CONTEXT_FEATURES, n_trees=500,
            params={"learning_rate": 0.02, "max_depth": 4, "num_leaves": 12,
                    "min_child_samples": 60, "colsample_bytree": 0.3}),
        "gbm: production inputs only": GbmModel(lineup.PRODUCTION_FEATURES, F.CONTEXT_FEATURES,
                                                n_trees=300),
        "gbm: seed 1": GbmModel(everything, F.CONTEXT_FEATURES, n_trees=300, params={"seed": 1}),
        "gbm: seed 2": GbmModel(everything, F.CONTEXT_FEATURES, n_trees=300, params={"seed": 2}),
    })
    blends = dict(lineup.HEADLINE_BLENDS)
    blends.update({
        "model/elo+cal": ("model/elo",), "model/glicko+cal": ("model/glicko",),
        "model/gbm+cal": ("model/gbm",),
        "stack: logistic + gbm + glicko": (lineup.PRODUCTION_MODEL, "model/gbm", "model/glicko"),
    })
    out = walk_forward(table, models, data.folds, blends=blends)
    ref = out.prob(lineup.PRODUCTION_MODEL)
    print("| Model | Log loss | Brier | Accuracy | Calib. slope | "
          "Δ log loss vs production (95% CI) |\n|---|---|---|---|---|---|")
    for name in out.logit:
        data.line(name, out.prob(name), ref=ref)
    mean = sigmoid((out.logit[lineup.PRODUCTION_MODEL] + out.logit["model/gbm"]) / 2)
    data.line("plain average of logistic and gbm log-odds", mean, ref=ref)
    for name in ("model/logistic-v1+cal", "model/stack"):
        print(f"\n{name} weights by fold:")
        for start, weights in out.blend_weights[name]:
            print(f"  {start}: " + ", ".join(f"{w:.3f}" for w in weights))


# ── E-009: does rating uncertainty explain forecast error? ───────────────────


def _rd_columns(table) -> tuple[np.ndarray, np.ndarray]:
    i = F.FIGHTER_FEATURES.index("glicko_rd")
    a, b = table.fighter_a[:, i], table.fighter_b[:, i]
    return np.maximum(a, b), (a + b) / 2


def cmd_uncertainty(data: Data) -> None:
    table = data.table()
    out = walk_forward(table, {"m": lineup.production_model()}, data.folds)
    frame = report.scored_frame(out, data.market)
    rd_max, rd_mean = (v[table.decisive] for v in _rd_columns(table))
    frame["rd_max"], frame["rd_mean"] = rd_max, rd_mean
    frame = frame[frame["day"] >= pd.Timestamp(lineup.SCORE_FROM)]
    print(f"RD of the less certain fighter: min {frame['rd_max'].min():.0f}, "
          f"median {frame['rd_max'].median():.0f}, max {frame['rd_max'].max():.0f}\n")
    labels = ["under 155", "155-165", "165-175", "175-185", "185-199", "200 (a debutant)"]
    bucket = pd.cut(frame["rd_max"], [0, 155, 165, 175, 185, 199.999, 201], labels=labels)

    print("Production model by the less certain fighter's rating deviation (all scored bouts)\n")
    print("| Larger RD of the two | n | Log loss | Brier | Accuracy | Mean confidence | "
          "Calib. slope |\n|---|---|---|---|---|---|---|")
    for label in labels:
        part = frame[bucket == label]
        y, p = part["y"].to_numpy(), part["p_m"].to_numpy()
        s = metrics.summarize(y, p)
        print(f"| {label} | {len(part)} | {s['log_loss']:.4f} | {s['brier']:.4f} | "
              f"{s['accuracy']:.4f} | {np.maximum(p, 1 - p).mean():.4f} | "
              f"{s['calibration_slope']:.2f} |")
    print("\nThe same buckets on bouts with a market price: model against market (paired)\n")
    priced = frame[frame["p_market"].notna()]
    _print(report.breakdown(priced, bucket.loc[priced.index], "m", "market"))

    # Would letting the model's confidence depend on RD have helped? A second-level
    # model  z' = z·(a + b·rd)  fitted each year on earlier out-of-sample forecasts.
    z = np.log(frame["p_m"] / (1 - frame["p_m"])).to_numpy()
    y, years = frame["y"].to_numpy(), frame["year"].to_numpy()
    events = frame["event_id"].to_numpy()
    full = report.scored_frame(out, data.market)
    full["rd_max"], full["rd_mean"] = (v[table.decisive] for v in _rd_columns(table))
    full = full[full["p_m"].notna()]
    fz = np.log(full["p_m"] / (1 - full["p_m"])).to_numpy()
    fy, fyears = full["y"].to_numpy(), full["year"].to_numpy()
    print("Confidence allowed to depend on RD (walk-forward, fitted on earlier forecasts)\n")
    print("| Second-level model | Log loss | Δ log loss vs production (95% CI) | "
          "last fitted weights |\n|---|---|---|---|")
    base = metrics.per_forecast_log_loss(y, frame["p_m"].to_numpy())
    for name, column in (("slope only", None), ("slope + slope×mean RD", "rd_mean"),
                         ("slope + slope×max RD", "rd_max")):
        adjusted, weights = np.full(len(frame), np.nan), None

        def design(logodds, source, column=column):
            if column is None:
                return logodds[:, None]
            return np.column_stack([logodds, logodds * (source[column].to_numpy() - 170) / 30])

        for year in sorted(set(years)):
            weights = fit_logistic(design(fz, full)[fyears < year], fy[fyears < year], l2=1e-3)
            adjusted[years == year] = sigmoid(design(z, frame)[years == year] @ weights)
        d = paired_difference(metrics.per_forecast_log_loss(y, adjusted), base, events,
                              n_resamples=2000)
        print(f"| {name} | {metrics.log_loss(y, adjusted):.4f} | "
              f"{report.format_interval(d, signed=True)} | "
              f"{', '.join(f'{w:+.3f}' for w in weights)} |")


# ── E-010: method of victory ─────────────────────────────────────────────────

_METHOD_KEYS = ("distance_ll", "distance_acc", "method_ll", "exact_ll")


def _method_walk_forward(data: Data, table, model: MethodModel) -> np.ndarray:
    """Out-of-sample P(method | A wins), P(method | B wins) for every bout from the first fold."""
    given = np.full((len(table), 2, 3), np.nan)
    for fold in data.folds:
        start, end = np.datetime64(fold.start, "D"), np.datetime64(fold.end, "D")
        test = np.flatnonzero((table.days >= start) & (table.days < end))
        train = np.flatnonzero((table.days < start) & table.decisive)
        if len(test) == 0 or len(train) == 0:
            continue
        model.fit(table, train)
        given[test] = model.predict(table, test)
    return given


def _method_scores(table, p_a: np.ndarray, given: np.ndarray, mask: np.ndarray) -> dict:
    classes, y = method_classes(table)[mask], table.y[mask]
    joint = outcome_probabilities(p_a[mask], given[mask])
    distance, went = joint[:, 2] + joint[:, 5], (classes == 2).astype(float)
    marginal = joint[:, :3] + joint[:, 3:]
    r = np.arange(len(classes))
    return {
        "distance_ll": metrics.per_forecast_log_loss(went, distance),
        "distance_acc": ((distance > 0.5) == (went == 1)).astype(float),
        "method_ll": -np.log(marginal[r, classes]),
        "exact_ll": -np.log(joint[r, classes + 3 * (y == 0).astype(int)]),
        "_distance": distance, "_went": went, "_marginal": marginal, "_classes": classes,
    }


def _method_table(variants: dict[str, dict], events: np.ndarray, reference: str) -> None:
    print("| Forecaster | Goes the distance: log loss | accuracy | Method (KO/SUB/DEC): log loss | "
          "Winner and method (6 outcomes): log loss |\n|---|---|---|---|---|")
    for name, s in variants.items():
        cells = [report.format_interval(cluster_bootstrap(s[k], events, n_resamples=1000),
                                        3 if k == "distance_acc" else 4) for k in _METHOD_KEYS]
        print(f"| {name} | " + " | ".join(cells) + " |")
    print(f"\nPaired differences against '{reference}' (negative = better):\n")
    print("| Forecaster | Δ distance log loss | Δ method log loss | Δ winner-and-method log loss |"
          "\n|---|---|---|---|")
    ref = variants[reference]
    for name, s in variants.items():
        if name == reference:
            continue
        cells = [report.format_interval(
            paired_difference(s[k], ref[k], events, n_resamples=1000), signed=True)
            for k in ("distance_ll", "method_ll", "exact_ll")]
        print(f"| {name} | " + " | ".join(cells) + " |")
    print()


def _method_section(data: Data, table, p_win: np.ndarray, mask: np.ndarray) -> None:
    """The frozen method model against its baselines on the bouts in ``mask``."""
    mask = mask & (method_classes(table) >= 0) & ~np.isnan(p_win)
    events = data.events[mask]
    coin = np.full(len(table), 0.5)
    base = _method_walk_forward(data, table, MethodModel((), (), ()))
    context = _method_walk_forward(data, table, MethodModel((), (), BOUT_FEATURES))
    full = _method_walk_forward(data, table, MethodModel())
    variants = {
        "coin flip × past base rates": _method_scores(table, coin, base, mask),
        "win model × past base rates": _method_scores(table, p_win, base, mask),
        "win model × division/rounds only": _method_scores(table, p_win, context, mask),
        "win model × method model": _method_scores(table, p_win, full, mask),
    }
    s = variants["win model × method model"]
    counts = np.bincount(s["_classes"], minlength=3)
    print(f"bouts with a winner and a KO/SUB/DEC ending: {int(mask.sum())} "
          f"(KO/TKO {counts[0]}, SUB {counts[1]}, DEC {counts[2]})\n")
    _method_table(variants, events, "win model × division/rounds only")
    print("| Method | Mean forecast | Observed share |\n|---|---|---|")
    for k, name in enumerate(METHODS):
        print(f"| {name} | {s['_marginal'][:, k].mean():.4f} | {(s['_classes'] == k).mean():.4f} |")
    print("\n| Forecast P(goes the distance) | n | Mean forecast | Went the distance |\n"
          "|---|---|---|---|")
    edges = [0, 0.3, 0.4, 0.5, 0.6, 0.7, 1.0]
    for lo, hi in zip(edges, edges[1:], strict=False):
        sel = (s["_distance"] >= lo) & (s["_distance"] < hi)
        if sel.sum():
            print(f"| {lo:.1f}–{hi:.1f} | {int(sel.sum())} | {s['_distance'][sel].mean():.3f} | "
                  f"{s['_went'][sel].mean():.3f} |")
    print()


def cmd_method(data: Data) -> None:
    table = data.table()
    p_win = walk_forward(table, {"m": lineup.production_model()}, data.folds).prob("m")
    scored = data.scored
    _method_section(data, table, p_win, scored)

    mask = scored & (method_classes(table) >= 0) & ~np.isnan(p_win)
    events = data.events[mask]
    print("Variants of the method model (all with the production win model)\n")
    settings = {
        "frozen method model (last 8 years, C=0.01)": MethodModel(),
        "C=0.003": MethodModel(c=0.003),
        "C=0.1": MethodModel(c=0.1),
        "trained on all history": MethodModel(window_years=None),
        "trained on all history, C=0.1": MethodModel(window_years=None, c=0.1),
        "trained on the last 6 years": MethodModel(window_years=6),
        "trained on the last 12 years": MethodModel(window_years=12),
        "winner's inputs + bout only": MethodModel(loser=()),
        "loser's inputs + bout only": MethodModel(winner=()),
        "fighters' inputs, no bout context": MethodModel(bout=()),
        "finish records only + bout": MethodModel(
            winner=("ko_win_rate", "sub_win_rate", "dec_win_rate"),
            loser=("ko_loss_rate", "sub_loss_rate", "dec_loss_rate")),
        "recent in-fight rates only + bout": MethodModel(
            winner=("w_kd_p15", "w_sub_p15", "w_td_p15", "w_slpm", "w_ctrl_share"),
            loser=("w_kd_abs_p15", "w_sub_abs_p15", "w_td_abs_p15", "w_sapm")),
        "without age": MethodModel(winner=WINNER_FEATURES[:-1], loser=LOSER_FEATURES[:-1]),
        "without UFC experience": MethodModel(
            winner=tuple(n for n in WINNER_FEATURES if n != "log_bouts"),
            loser=tuple(n for n in LOSER_FEATURES if n != "log_bouts")),
    }
    variants = {name: _method_scores(table, p_win, _method_walk_forward(data, table, m), mask)
                for name, m in settings.items()}
    _method_table(variants, events, "frozen method model (last 8 years, C=0.01)")



# ── leakage probes on the real data ──────────────────────────────────────────


def cmd_leakage(data: Data) -> None:
    """Two probes that would fail if any forecast could see its own or a later bout.

    Nothing is scored here, so running it over the blind window reveals nothing.
    """
    def same(a, b):
        return np.array_equal(a, b, equal_nan=True)

    def forecasts(bouts, stats):
        table = F.build_feature_table(bouts, data.attributes, stats)
        folds = make_folds(lineup.FIRST_FOLD, bouts[-1].day, months=lineup.REFIT_MONTHS)
        return table, walk_forward(table, {"m": lineup.production_model()}, folds).prob("m")

    full, p_full = forecasts(data.bouts, data.stats)
    last = data.bouts[-1].day
    cuts = [date(last.year - 1, 1, 1), date(last.year - 1, 7, 1), date(last.year, 1, 1),
            date(last.year, 6, 1)]
    print("| Probe | Cut date | Earlier bouts | Result |\n|---|---|---|---|")
    for cut in cuts:
        part = [b for b in data.bouts if b.day < cut]
        table, p = forecasts(part, data.stats)
        n = len(part)
        ok = (same(table.diff, full.diff[:n]) and same(table.context, full.context[:n])
              and same(table.fighter_a, full.fighter_a[:n])
              and same(table.fighter_b, full.fighter_b[:n]) and same(p, p_full[:n]))
        print(f"| delete every bout from the cut on | {cut} | {n} | features and forecasts "
              f"{'bit-identical' if ok else 'DIFFER'} |")
    rng = np.random.default_rng(0)
    for cut in cuts[:2]:
        bouts, stats = [], dict(data.stats)
        for b in data.bouts:
            if b.day >= cut and b.decisive:
                b = replace(b, outcome="a" if rng.random() < 0.5 else "b", method="KO/TKO",
                            duration_s=60, end_round=1)
                if b.fight_id in stats:
                    stats[b.fight_id] = {f: rng.permutation(v)
                                         for f, v in stats[b.fight_id].items()}
            bouts.append(b)
        _, p = forecasts(bouts, stats)
        before = data.days < np.datetime64(cut)
        first_day = data.days == data.days[~before].min()
        ok = same(p[before], p_full[before]) and same(p[first_day], p_full[first_day])
        moved = int((p[~before] != p_full[~before]).sum())
        print(f"| scramble every result and statistic from the cut on | {cut} | "
              f"{int(before.sum())} | earlier forecasts and the cut day's own forecasts "
              f"{'bit-identical' if ok else 'DIFFER'}; {moved} of {int((~before).sum())} later "
              f"forecasts moved |")


# ── E-007 / E-008: the full report ───────────────────────────────────────────


def _cell(value, signed: bool) -> str:
    if hasattr(value, "estimate"):
        return report.format_interval(value, signed=signed)
    if isinstance(value, (float, np.floating)):
        return "" if np.isnan(value) else f"{value:.4f}"
    return str(value)


def _print(frame: pd.DataFrame) -> None:
    """A DataFrame as a Markdown table; intervals as ``estimate (lower to upper)``."""
    out = frame.reset_index()
    print("| " + " | ".join(str(c) for c in out.columns) + " |")
    print("|" + "---|" * len(out.columns))
    for _, row in out.iterrows():
        print("| " + " | ".join(_cell(row[c], str(c).startswith("d_")) for c in out.columns)
              + " |")
    print()


def cmd_report(data: Data) -> None:
    table = data.table()
    out = walk_forward(table, lineup.headline_models(), data.folds, blends=lineup.HEADLINE_BLENDS)
    frame = report.add_baselines(report.scored_frame(out, data.market))
    if data.blind:
        window = frame[frame["day"] >= pd.Timestamp(lineup.BLIND_FROM)]
        label = f"BLIND TEST {lineup.BLIND_FROM} → {frame['day'].max().date()}"
    else:
        window = frame[frame["day"] >= pd.Timestamp(lineup.SCORE_FROM)]
        label = f"DEVELOPMENT {lineup.SCORE_FROM} → {frame['day'].max().date()}"
    prod = lineup.PRODUCTION_MODEL
    names = ["coin", "corner", "younger", "veteran", "model/elo", "model/glicko", prod,
             "model/logistic-v1+cal", "model/gbm", "model/stack", "market"]
    print(f"## {label}\n")
    print(f"decisive bouts {len(window)}, events {window['event_id'].nunique()}, "
          f"with a market price {int(window['p_market'].notna().sum())}, "
          f"fighter A won {window['y'].mean():.4f}\n")

    print("### All scored bouts\n")
    _print(report.metric_table(window, names))

    print("### Bouts with a market price: each forecaster against the market (paired)\n")
    matched = window[window["p_market"].notna()]
    _print(report.metric_table(matched, names))
    rows = [report.versus(matched, n, "market") for n in names if n != "market"]
    _print(pd.DataFrame(rows).set_index("model").drop(columns=["reference"]))

    print("### Production model against the other models (all scored bouts, paired)\n")
    rows = [report.versus(window, prod, other) for other in
            ("coin", "model/elo", "model/glicko", "model/logistic-v1+cal", "model/gbm",
             "model/stack")]
    _print(pd.DataFrame(rows).set_index("reference").drop(columns=["model"]))

    print("### Does the model add anything to the market? (walk-forward blend)\n")
    blended = report.blend_test(frame, prod)
    blended = blended[blended["day"] >= window["day"].min()]
    _print(report.metric_table(blended, ["market", "market_recal", "blend", prod]))
    rows = [report.versus(blended, a, b) for a, b in
            (("market_recal", "market"), ("blend", "market"), ("blend", "market_recal"))]
    _print(pd.DataFrame(rows).set_index(["model", "reference"]))
    weights = blended.groupby("year")[["w_market", "w_model"]].first()
    print("blend weights by year (fitted on all earlier bouts):\n")
    _print(weights)

    print("### Production model against the market, by segment (bouts with a price)\n")
    m = matched
    debut = np.where((m["bouts_a"] == 0) & (m["bouts_b"] == 0), "both debuting",
                     np.where((m["bouts_a"] == 0) | (m["bouts_b"] == 0), "one debuting",
                              np.where(np.minimum(m["bouts_a"], m["bouts_b"]) >= 5,
                                       "both 5+ UFC bouts", "both 1+, one under 5")))
    segments = {
        "year": "year",
        "division": "weight_class",
        "gender": "gender",
        "title fight": "title",
        "scheduled for five rounds": "five_rounds",
        "experience": pd.Series(debut, index=m.index),
        "market favourite's probability": report.favourite_bucket(m["p_market"]),
        "model favourite's probability": report.favourite_bucket(m[f"p_{prod}"]),
        "model and market pick": pd.Series(
            np.where((m[f"p_{prod}"] > 0.5) == (m["p_market"] > 0.5), "same fighter",
                     "different fighters"), index=m.index),
    }
    for title, by in segments.items():
        print(f"**By {title}**\n")
        _print(report.breakdown(m, by, prod, "market"))

    print("### Calibration of the production model (all scored bouts, favourite view)\n")
    y, p = window["y"].to_numpy(), window[f"p_{prod}"].to_numpy()
    print("| Forecast | n | Mean forecast | Favourite won |\n|---|---|---|---|")
    for b in metrics.calibration_bins(y, p, n_bins=10):
        print(f"| {b.lower:.2f}–{b.upper:.2f} | {b.count} | {b.mean_forecast:.3f} | "
              f"{b.observed_rate:.3f} |")
    print(f"\nlargest production forecast: {np.maximum(p, 1 - p).max():.3f}; "
          f"mean forecast for fighter A: {p.mean():.4f} (A won {y.mean():.4f})")

    print("\n### Method of victory (frozen method model; no market comparison available)\n")
    in_window = data.scored & (table.days >= np.datetime64(window["day"].min().date()))
    _method_section(data, table, out.prob(prod), in_window)


COMMANDS = {"market": cmd_market, "ratings": cmd_ratings, "performance": cmd_performance,
            "families": cmd_families, "settings": cmd_settings, "models": cmd_models,
            "uncertainty": cmd_uncertainty, "method": cmd_method, "leakage": cmd_leakage,
            "report": cmd_report}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("experiment", choices=COMMANDS)
    parser.add_argument("--blind", action="store_true",
                        help="load and score the blind window (report only)")
    args = parser.parse_args()
    if args.blind and args.experiment not in ("report", "leakage"):
        parser.error("--blind is only for the final report (and the leakage probes, which "
                     "score nothing): tuning experiments never see the blind window")
    COMMANDS[args.experiment](Data(blind=args.blind))
    return 0


if __name__ == "__main__":
    sys.exit(main())
