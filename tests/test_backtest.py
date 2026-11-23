"""The walk-forward harness: refit cut-offs are respected at both levels."""

from dataclasses import replace
from datetime import date, timedelta

import numpy as np
import pytest

from agentpredict.modeling.backtest import Fold, make_folds, walk_forward
from agentpredict.modeling.features import build_feature_table
from agentpredict.modeling.models import EloModel, LogisticModel

FEATURES = ("d_elo", "d_log_bouts", "d_c_slpm", "d_c_sapm")


@pytest.fixture(scope="module")
def table(league):
    return build_feature_table(league.bouts, league.attributes, league.stats)


@pytest.fixture(scope="module")
def folds(table):
    days = table.days.astype(object)
    return make_folds(date(days[0].year + 1, 1, 1), days[-1], months=6)


class SpyModel:
    """Records what it was shown, forecasts nothing interesting."""

    def __init__(self):
        self.fits = []          # (latest training day, n rows, all rows decisive)
        self.predictions = []   # (earliest, latest) day forecast after each fit

    def fit(self, table, rows):
        days = table.days[rows]
        self.fits.append((days.max().astype(object), len(rows), bool(table.decisive[rows].all())))

    def predict_logit(self, table, rows):
        days = table.days[rows]
        self.predictions.append((days.min().astype(object), days.max().astype(object)))
        return np.zeros(len(rows))


def test_make_folds_are_consecutive_and_cover_the_range():
    folds = make_folds(date(2012, 1, 1), date(2014, 3, 15), months=12)
    assert folds == [Fold(date(2012, 1, 1), date(2013, 1, 1)),
                     Fold(date(2013, 1, 1), date(2014, 1, 1)),
                     Fold(date(2014, 1, 1), date(2015, 1, 1))]
    halves = make_folds(date(2012, 1, 1), date(2012, 12, 31), months=6)
    assert [f.start for f in halves] == [date(2012, 1, 1), date(2012, 7, 1)]


def test_every_fit_sees_only_decisive_bouts_dated_before_its_fold(table, folds):
    spy = SpyModel()
    out = walk_forward(table, {"spy": spy}, folds)
    assert len(spy.fits) == len(folds) == len(spy.predictions)
    for fold, (latest_train, n, all_decisive), (first_test, last_test) in zip(
            folds, spy.fits, spy.predictions, strict=True):
        assert latest_train < fold.start <= first_test and last_test < fold.end
        assert n > 0 and all_decisive
    # Expanding window: each refit sees at least as much as the one before.
    assert [n for _, n, _ in spy.fits] == sorted(n for _, n, _ in spy.fits)
    # Bouts before the first fold get no forecast; everything after does.
    before = table.days < np.datetime64(folds[0].start)
    assert np.isnan(out.logit["spy"][before]).all() and not np.isnan(out.logit["spy"][~before]).any()
    assert all(t == f.start - timedelta(days=1) for f in folds
               for t in out.trained_through[(table.days >= np.datetime64(f.start))
                                            & (table.days < np.datetime64(f.end))])


def test_train_from_drops_early_bouts(table, folds):
    spy_all, spy_late = SpyModel(), SpyModel()
    walk_forward(table, {"spy": spy_all}, folds)
    walk_forward(table, {"spy": spy_late}, folds, train_from=folds[1].start)
    assert spy_late.fits[-1][1] < spy_all.fits[-1][1]


def _rewrite_outcomes_from(table, day, seed=0):
    rng = np.random.default_rng(seed)
    bouts = [replace(b, outcome=str(rng.choice(["a", "b"]))) if b.day >= day else b
             for b in table.bouts]
    performance = table.performance.copy()
    later = table.days >= np.datetime64(day)
    performance[later] = rng.random(int(later.sum()))
    return replace(table, bouts=bouts, performance=performance)


def test_forecasts_do_not_change_when_results_in_or_after_their_fold_are_rewritten(table, folds):
    """Hold the features fixed and scramble every label from a fold onward."""
    blends = {"lr/cal": ["lr"], "stack": ["lr", "elo"]}

    def run(t):
        return walk_forward(
            t, {"lr": LogisticModel(FEATURES, l2=5.0, performance_weight=0.3), "elo": EloModel()},
            folds, blends=blends, min_blend_rows=50)

    pivot = folds[len(folds) // 2]
    base, scrambled = run(table), run(_rewrite_outcomes_from(table, pivot.start))
    upto = table.days < np.datetime64(pivot.end)
    for name in ("lr", "elo", "lr/cal", "stack"):
        assert np.array_equal(base.logit[name][upto], scrambled.logit[name][upto], equal_nan=True)
    after = ~upto
    assert not np.array_equal(base.logit["lr"][after], scrambled.logit["lr"][after])
    assert not np.array_equal(base.logit["stack"][after], scrambled.logit["stack"][after])


def test_truncating_the_data_leaves_earlier_forecasts_bit_identical(league, table, folds):
    cut = len(league.bouts) * 2 // 3
    short = build_feature_table(league.bouts[:cut], league.attributes, league.stats)
    blends = {"lr/cal": ["lr"]}
    full = walk_forward(table, {"lr": LogisticModel(FEATURES, l2=5.0)}, folds, blends=blends,
                        min_blend_rows=50)
    part = walk_forward(short, {"lr": LogisticModel(FEATURES, l2=5.0)}, folds, blends=blends,
                        min_blend_rows=50)
    for name in ("lr", "lr/cal"):
        assert np.array_equal(full.logit[name][:cut], part.logit[name], equal_nan=True)


def test_second_level_models_use_only_earlier_out_of_sample_forecasts(table, folds):
    out = walk_forward(table, {"lr": LogisticModel(FEATURES, l2=5.0)}, folds,
                       blends={"lr/cal": ["lr"]}, min_blend_rows=100)
    first_level = ~np.isnan(out.logit["lr"])
    second_level = ~np.isnan(out.logit["lr/cal"])
    # The calibrator needs history, so it starts later than the model it calibrates …
    assert first_level.sum() > second_level.sum() > 0
    assert not (second_level & ~first_level).any()
    # … and each of its fits is recorded against the fold it was used for.
    starts = [start for start, _ in out.blend_weights["lr/cal"]]
    assert starts == sorted(starts) and starts[0] > folds[0].start
    first_cal_day = table.days[second_level].min()
    seen = (table.days < first_cal_day) & first_level & table.decisive
    assert seen.sum() >= 100
