import math

import numpy as np
import pytest

from agentpredict.evaluation import metrics as m
from agentpredict.evaluation.bootstrap import cluster_bootstrap, paired_difference


def test_reference_scores_for_a_coin_flip_forecaster():
    y = [1, 0, 1, 0]
    p = [0.5] * 4
    assert m.log_loss(y, p) == pytest.approx(math.log(2))
    assert m.brier_score(y, p) == pytest.approx(0.25)
    assert m.accuracy(y, p) == pytest.approx(0.5)


def test_scores_match_hand_computation():
    y, p = [1, 0], [0.8, 0.3]
    assert m.log_loss(y, p) == pytest.approx(-(math.log(0.8) + math.log(0.7)) / 2)
    assert m.brier_score(y, p) == pytest.approx((0.04 + 0.09) / 2)
    assert m.accuracy(y, p) == 1.0


def test_metrics_are_invariant_to_fighter_ordering():
    rng = np.random.default_rng(1)
    p = rng.uniform(0.05, 0.95, 500)
    y = (rng.uniform(size=500) < p).astype(int)
    flip = rng.uniform(size=500) < 0.5
    p2, y2 = np.where(flip, 1 - p, p), np.where(flip, 1 - y, y)
    for fn in (m.log_loss, m.brier_score, m.accuracy, m.expected_calibration_error):
        assert fn(y, p) == pytest.approx(fn(y2, p2))


def test_log_loss_is_finite_for_a_confident_miss():
    assert math.isfinite(m.log_loss([0], [1.0]))


def test_input_validation():
    with pytest.raises(ValueError):
        m.log_loss([1, 2], [0.5, 0.5])
    with pytest.raises(ValueError):
        m.brier_score([1], [1.2])
    with pytest.raises(ValueError):
        m.accuracy([], [])
    with pytest.raises(ValueError):
        m.log_loss([1, 0], [0.5])


def test_calibration_of_a_perfectly_calibrated_forecaster():
    rng = np.random.default_rng(7)
    p = rng.uniform(0.02, 0.98, 40_000)
    y = (rng.uniform(size=p.size) < p).astype(int)
    assert m.expected_calibration_error(y, p) < 0.015
    slope, intercept = m.calibration_slope_intercept(y, p)
    assert slope == pytest.approx(1.0, abs=0.05)
    assert intercept == pytest.approx(0.0, abs=0.05)
    for b in m.calibration_bins(y, p):
        assert 0.5 <= b.lower < b.upper <= 1.0
        assert abs(b.mean_forecast - b.observed_rate) < 0.03


def test_overconfident_forecaster_has_slope_below_one():
    rng = np.random.default_rng(3)
    truth = rng.uniform(0.2, 0.8, 20_000)
    y = (rng.uniform(size=truth.size) < truth).astype(int)
    logit = np.log(truth / (1 - truth)) * 2.0  # exaggerate every forecast
    overconfident = 1 / (1 + np.exp(-logit))
    slope, _ = m.calibration_slope_intercept(y, overconfident)
    assert slope == pytest.approx(0.5, abs=0.05)
    assert m.expected_calibration_error(y, overconfident) > 0.05


def test_summarize_reports_the_full_metric_set():
    out = m.summarize([1, 0, 1, 1, 0, 0], [0.7, 0.4, 0.6, 0.8, 0.3, 0.55])
    assert set(out) == {
        "n", "log_loss", "brier", "accuracy", "ece", "calibration_slope", "calibration_intercept",
    }
    assert out["n"] == 6


def test_cluster_bootstrap_interval_covers_the_estimate():
    rng = np.random.default_rng(0)
    scores = rng.normal(0.6, 0.2, 600)
    events = np.repeat(np.arange(50), 12)
    ci = cluster_bootstrap(scores, events, n_resamples=500)
    assert ci.lower < ci.estimate < ci.upper
    assert ci.estimate == pytest.approx(scores.mean())


def test_clustered_interval_is_wider_when_scores_share_event_effects():
    rng = np.random.default_rng(0)
    events = np.repeat(np.arange(40), 12)
    scores = rng.normal(0, 1, 40)[events] + rng.normal(0, 0.3, events.size)
    clustered = cluster_bootstrap(scores, events, n_resamples=800)
    naive = cluster_bootstrap(scores, np.arange(events.size), n_resamples=800)
    assert (clustered.upper - clustered.lower) > 2 * (naive.upper - naive.lower)


def test_paired_difference_detects_a_consistently_better_forecaster():
    rng = np.random.default_rng(5)
    events = np.repeat(np.arange(60), 10)
    base = rng.normal(0.65, 0.25, events.size)
    better = base - 0.02 + rng.normal(0, 0.01, events.size)
    ci = paired_difference(better, base, events, n_resamples=800)
    assert ci.estimate == pytest.approx(-0.02, abs=0.005)
    assert ci.excludes(0.0)


def test_bootstrap_is_deterministic_for_a_seed():
    scores = np.linspace(0, 1, 100)
    events = np.repeat(np.arange(10), 10)
    assert cluster_bootstrap(scores, events, seed=42) == cluster_bootstrap(scores, events, seed=42)
