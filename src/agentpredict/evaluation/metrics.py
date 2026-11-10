"""Scoring rules and calibration measures for binary probabilistic forecasts.

Conventions: ``y`` is 1 when the event happened and 0 otherwise; ``p`` is the
forecast probability of the event. Because each fight can be described from
either fighter's side, every metric here is invariant to which fighter is
labelled "the event" *provided the forecast is flipped along with the label* —
callers should score each fight once, from a side chosen without reference to
the outcome.

Lower is better for log loss and Brier score. Reference points for a
two-outcome contest: always forecasting 0.5 scores log loss 0.6931 and Brier
0.25.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np

__all__ = [
    "log_loss",
    "brier_score",
    "accuracy",
    "CalibrationBin",
    "calibration_bins",
    "expected_calibration_error",
    "calibration_slope_intercept",
    "summarize",
]

_EPS = 1e-12


def _arrays(y, p) -> tuple[np.ndarray, np.ndarray]:
    y = np.asarray(y, dtype=float)
    p = np.asarray(p, dtype=float)
    if y.shape != p.shape or y.ndim != 1:
        raise ValueError(f"y and p must be 1-D and the same length: {y.shape} vs {p.shape}")
    if y.size == 0:
        raise ValueError("cannot score an empty set of forecasts")
    if not np.isin(y, (0.0, 1.0)).all():
        raise ValueError("y must contain only 0 and 1")
    if not ((p >= 0) & (p <= 1)).all():
        raise ValueError("p must lie in [0, 1]")
    return y, p


def per_forecast_log_loss(y, p) -> np.ndarray:
    y, p = _arrays(y, p)
    p = np.clip(p, _EPS, 1 - _EPS)
    return -(y * np.log(p) + (1 - y) * np.log(1 - p))


def per_forecast_brier(y, p) -> np.ndarray:
    y, p = _arrays(y, p)
    return (p - y) ** 2


def log_loss(y, p) -> float:
    return float(per_forecast_log_loss(y, p).mean())


def brier_score(y, p) -> float:
    return float(per_forecast_brier(y, p).mean())


def accuracy(y, p) -> float:
    """Share of fights where the side given more than 50% won.

    A forecast of exactly 0.5 is a coin flip and earns half credit, so the
    result does not depend on which fighter happened to be listed first.
    """
    y, p = _arrays(y, p)
    correct = np.where(p == 0.5, 0.5, ((p > 0.5) == (y == 1)).astype(float))
    return float(correct.mean())


@dataclass(frozen=True)
class CalibrationBin:
    lower: float
    upper: float
    count: int
    mean_forecast: float
    observed_rate: float


def _favourite_view(y: np.ndarray, p: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Re-express each forecast from the favoured side (confidence in [0.5, 1])."""
    flip = p < 0.5
    return np.where(flip, 1 - y, y), np.where(flip, 1 - p, p)


def calibration_bins(y, p, *, n_bins: int = 10, favourite_view: bool = True) -> list[CalibrationBin]:
    """Reliability-diagram bins.

    With ``favourite_view`` (default) forecasts are folded onto [0.5, 1] —
    "when we said 70%, did the favourite win 70% of the time?" — which is the
    natural reading for a symmetric two-fighter contest and avoids the
    artefact of the arbitrary fighter ordering mirroring every point.
    """
    y, p = _arrays(y, p)
    lo = 0.0
    if favourite_view:
        y, p = _favourite_view(y, p)
        lo = 0.5
    edges = np.linspace(lo, 1.0, n_bins + 1)
    index = np.clip(np.digitize(p, edges[1:-1], right=False), 0, n_bins - 1)
    bins = []
    for i in range(n_bins):
        mask = index == i
        if not mask.any():
            continue
        bins.append(
            CalibrationBin(
                lower=float(edges[i]),
                upper=float(edges[i + 1]),
                count=int(mask.sum()),
                mean_forecast=float(p[mask].mean()),
                observed_rate=float(y[mask].mean()),
            )
        )
    return bins


def expected_calibration_error(y, p, *, n_bins: int = 10) -> float:
    """Count-weighted mean |forecast − observed| over favourite-view bins."""
    bins = calibration_bins(y, p, n_bins=n_bins)
    total = sum(b.count for b in bins)
    return float(sum(b.count * abs(b.mean_forecast - b.observed_rate) for b in bins) / total)


def calibration_slope_intercept(y, p, *, iterations: int = 50) -> tuple[float, float]:
    """Logistic recalibration fit: logit(P(y)) = intercept + slope · logit(p).

    A perfectly calibrated forecaster has slope 1 and intercept 0. Slope below
    1 means over-confidence (forecasts too extreme); above 1, under-confidence.
    Fitted by Newton's method; no external dependencies.
    """
    y, p = _arrays(y, p)
    x = np.log(np.clip(p, _EPS, 1 - _EPS) / np.clip(1 - p, _EPS, 1 - _EPS))
    design = np.column_stack([np.ones_like(x), x])
    beta = np.array([0.0, 1.0])
    for _ in range(iterations):
        mu = 1 / (1 + np.exp(-design @ beta))
        weights = np.clip(mu * (1 - mu), 1e-9, None)
        hessian = design.T @ (design * weights[:, None])
        step = np.linalg.solve(hessian + 1e-9 * np.eye(2), design.T @ (y - mu))
        beta = beta + step
        if np.abs(step).max() < 1e-10:
            break
    return float(beta[1]), float(beta[0])


def summarize(y, p) -> dict[str, float]:
    """The headline metric set reported for every model in every experiment."""
    slope, intercept = calibration_slope_intercept(y, p)
    return {
        "n": float(len(np.asarray(y))),
        "log_loss": log_loss(y, p),
        "brier": brier_score(y, p),
        "accuracy": accuracy(y, p),
        "ece": expected_calibration_error(y, p),
        "calibration_slope": slope,
        "calibration_intercept": intercept,
    }
