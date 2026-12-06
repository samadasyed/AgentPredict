"""Antisymmetry and basic correctness of the forecasting models."""

from dataclasses import replace

import numpy as np
import pytest

from agentpredict.modeling.features import CONTEXT_FEATURES, DIFF_FEATURES, build_feature_table
from agentpredict.modeling.models import (
    EloModel,
    GbmModel,
    GlickoModel,
    LogisticModel,
    LogitBlend,
    fit_logistic,
    logit,
    sigmoid,
)

FEATURES = ("d_elo", "d_log_bouts", "d_age", "d_c_slpm", "d_c_sapm", "d_a_slpm", "x_age_heavy")


@pytest.fixture(scope="module")
def table(league):
    return build_feature_table(league.bouts, league.attributes, league.stats)


def mirrored(table):
    """The same bouts with A and B exchanged, built by negating/swapping — no refit of state."""
    return replace(table, fighter_a=table.fighter_b, fighter_b=table.fighter_a, diff=-table.diff)


def models():
    return {
        "elo": EloModel(),
        "glicko": GlickoModel(),
        "lr": LogisticModel(FEATURES, l2=5.0),
        "lr-weighted": LogisticModel(FEATURES, l2=5.0, half_life_years=2.0),
        "lr-soft": LogisticModel(FEATURES, l2=5.0, performance_weight=0.5),
        "gbm": GbmModel(FEATURES, CONTEXT_FEATURES, n_trees=30),
    }


@pytest.mark.parametrize("name", list(models()))
def test_swapping_fighters_negates_the_log_odds_exactly(table, name):
    model = models()[name]
    train = np.flatnonzero(table.decisive)[:500]
    test = np.arange(500, len(table))
    model.fit(table, train)
    forward = model.predict_logit(table, test)
    backward = model.predict_logit(mirrored(table), test)
    assert np.array_equal(forward, -backward)
    assert np.array_equal(sigmoid(forward), 1 - sigmoid(backward)) or np.allclose(
        sigmoid(forward) + sigmoid(backward), 1.0, rtol=0, atol=1e-15)
    assert np.abs(forward).max() > 0.05, "the model should not be a constant"


def test_training_on_the_mirrored_table_gives_the_same_logistic_model(table):
    """No intercept + antisymmetric inputs: which corner is called A cannot matter."""
    rows = np.flatnonzero(table.decisive)
    left, right = LogisticModel(FEATURES, l2=5.0), LogisticModel(FEATURES, l2=5.0)
    left.fit(table, rows)
    flipped = mirrored(table)
    flipped.bouts = [replace(b, outcome={"a": "b", "b": "a"}.get(b.outcome, b.outcome))
                     for b in table.bouts]
    right.fit(flipped, rows)
    assert np.allclose(left.coef_, right.coef_, atol=1e-10)


def test_models_learn_the_planted_skill_signal(table):
    rows = np.flatnonzero(table.decisive)
    train, test = rows[: len(rows) * 2 // 3], rows[len(rows) * 2 // 3:]
    y = table.y[test]
    for name, model in models().items():
        model.fit(table, train)
        p = sigmoid(model.predict_logit(table, test))
        loss = -np.mean(y * np.log(p) + (1 - y) * np.log(1 - p))
        assert loss < 0.685, f"{name} should beat a coin flip on synthetic skill ({loss:.4f})"


def test_logistic_contributions_add_up_to_the_log_odds(table):
    model = LogisticModel(FEATURES, l2=5.0)
    rows = np.flatnonzero(table.decisive)
    model.fit(table, rows)
    x = table.diff_columns(FEATURES)[rows[:20]]
    assert np.allclose(model.contributions(x).sum(axis=1), model.predict_logit(table, rows[:20]))


def test_gbm_contributions_add_up_to_the_log_odds(table):
    model = GbmModel(FEATURES, CONTEXT_FEATURES, n_trees=30)
    rows = np.flatnonzero(table.decisive)
    model.fit(table, rows)
    i = int(rows[5])
    contributions = model.contributions(table.diff_columns(FEATURES)[i],
                                        table.context_columns(CONTEXT_FEATURES)[i])
    assert contributions.sum() == pytest.approx(model.predict_logit(table, np.array([i]))[0])


def test_gbm_is_deterministic(table):
    rows = np.flatnonzero(table.decisive)
    first, second = (GbmModel(FEATURES, CONTEXT_FEATURES, n_trees=20) for _ in range(2))
    first.fit(table, rows)
    second.fit(table, rows)
    assert np.array_equal(first.predict_logit(table, rows), second.predict_logit(table, rows))


def test_fit_logistic_recovers_known_coefficients_and_ridge_shrinks_them():
    rng = np.random.default_rng(0)
    x = rng.normal(size=(20_000, 2))
    y = (rng.random(20_000) < sigmoid(x @ np.array([1.0, -0.5]))).astype(float)
    assert fit_logistic(x, y) == pytest.approx([1.0, -0.5], abs=0.05)
    assert np.abs(fit_logistic(x, y, l2=5_000.0)).max() < 0.6


def test_logit_blend_with_one_member_is_a_calibration_slope():
    rng = np.random.default_rng(1)
    truth = rng.normal(0, 1, 30_000)
    y = (rng.random(30_000) < sigmoid(truth)).astype(float)
    overconfident = (2 * truth)[:, None]
    blend = LogitBlend()
    blend.fit(overconfident, y)
    assert blend.weights_[0] == pytest.approx(0.5, abs=0.03)
    assert np.allclose(blend.predict_logit(-overconfident), -blend.predict_logit(overconfident))


def test_logit_and_sigmoid_are_inverse():
    p = np.array([0.01, 0.3, 0.5, 0.9])
    assert sigmoid(logit(p)) == pytest.approx(p)
    assert set(FEATURES) <= set(DIFF_FEATURES)


def test_soft_labels_use_the_performance_score_where_one_exists(table):
    rows = np.flatnonzero(table.decisive)
    hard, soft = LogisticModel(FEATURES, l2=5.0), LogisticModel(FEATURES, l2=5.0,
                                                                performance_weight=0.5)
    hard.fit(table, rows)
    soft.fit(table, rows)
    assert not np.allclose(hard.coef_, soft.coef_)
    # Without any performance scores the soft model falls back to the plain labels.
    blank = replace(table, performance=np.full(len(table), np.nan))
    soft.fit(blank, rows)
    assert np.allclose(hard.coef_, soft.coef_)
