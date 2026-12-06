"""Win-probability models over the symmetric feature table.

Every model here outputs the *log-odds* that fighter A wins and is exactly
antisymmetric: describing the same bout with the fighters swapped negates the
log-odds, so P(A beats B) = 1 − P(B beats A) to floating-point precision.

* Rating models read a rating difference straight from the table.
* :class:`LogisticModel` is a ridge-penalised logistic regression on the
  antisymmetric inputs with **no intercept** — symmetric by construction.
* :class:`GbmModel` is gradient-boosted trees trained on both orientations of
  every bout; the forecast is half the difference of the two orientations'
  scores, which is antisymmetric whatever the trees learned.
* :class:`LogitBlend` is a no-intercept logistic regression on other models'
  out-of-sample log-odds. With one member it is a pure calibration slope; with
  several it is a stack. Being fitted on past out-of-sample forecasts only is
  the harness's job (:mod:`agentpredict.modeling.backtest`).

Models are fitted on row indices of a :class:`FeatureTable`, never on dates,
so the caller decides — and can test — exactly which bouts were visible.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Protocol

import numpy as np

from agentpredict.modeling.features import FIGHTER_FEATURES, FeatureTable

__all__ = [
    "Model",
    "EloModel",
    "GlickoModel",
    "LogisticModel",
    "GbmModel",
    "LogitBlend",
    "sigmoid",
    "logit",
    "fit_logistic",
]

_Q = math.log(10) / 400
_FI = {name: i for i, name in enumerate(FIGHTER_FEATURES)}


def sigmoid(z):
    return 1 / (1 + np.exp(-np.asarray(z, dtype=float)))


def logit(p):
    p = np.clip(np.asarray(p, dtype=float), 1e-9, 1 - 1e-9)
    return np.log(p / (1 - p))


class Model(Protocol):
    def fit(self, table: FeatureTable, rows: np.ndarray) -> None: ...

    def predict_logit(self, table: FeatureTable, rows: np.ndarray) -> np.ndarray: ...


# ── ratings as forecasters ───────────────────────────────────────────────────


class EloModel:
    """The Elo expectation from the pre-fight ratings; nothing to fit."""

    def fit(self, table: FeatureTable, rows: np.ndarray) -> None:
        pass

    def predict_logit(self, table: FeatureTable, rows: np.ndarray) -> np.ndarray:
        return _Q * table.diff_columns(["d_elo"])[rows, 0]


class GlickoModel:
    """The Glicko expectation: the rating gap, flattened by both fighters' uncertainty."""

    def fit(self, table: FeatureTable, rows: np.ndarray) -> None:
        pass

    def predict_logit(self, table: FeatureTable, rows: np.ndarray) -> np.ndarray:
        a, b = table.fighter_a[rows], table.fighter_b[rows]
        rd2 = a[:, _FI["glicko_rd"]] ** 2 + b[:, _FI["glicko_rd"]] ** 2
        g = 1 / np.sqrt(1 + 3 * _Q * _Q * rd2 / math.pi**2)
        return _Q * g * (a[:, _FI["glicko"]] - b[:, _FI["glicko"]])


# ── logistic regression ──────────────────────────────────────────────────────


def fit_logistic(x: np.ndarray, y: np.ndarray, *, l2: float = 0.0,
                 weights: np.ndarray | None = None, iterations: int = 100) -> np.ndarray:
    """No-intercept logistic regression by Newton's method.

    Minimises  Σ wᵢ·logloss(yᵢ, xᵢ·β) + (l2 / 2)·‖β‖².  Deterministic, and with
    the handful to a few hundred columns we use, a few milliseconds.
    """
    x = np.asarray(x, dtype=float)
    y = np.asarray(y, dtype=float)
    w = np.ones(len(y)) if weights is None else np.asarray(weights, dtype=float)
    beta = np.zeros(x.shape[1])
    ridge = l2 * np.eye(x.shape[1])
    for _ in range(iterations):
        mu = sigmoid(x @ beta)
        gradient = x.T @ (w * (mu - y)) + l2 * beta
        hessian = x.T @ (x * (w * np.clip(mu * (1 - mu), 1e-9, None))[:, None]) + ridge
        step = np.linalg.solve(hessian + 1e-9 * np.eye(x.shape[1]), gradient)
        beta = beta - step
        if np.abs(step).max() < 1e-10:
            break
    return beta


@dataclass
class LogisticModel:
    """Ridge logistic regression on antisymmetric inputs, no intercept.

    Inputs are divided by their training root-mean-square (not centred — a
    difference feature has mean zero by symmetry, and centring would break
    the antisymmetry). ``l2`` is the penalty on the standardised coefficients.
    ``half_life_years`` optionally down-weights old bouts.

    ``performance_weight`` softens the training labels: the target becomes
    (1 − w)·(A won) + w·(A's in-fight performance score), where a score
    exists. Who won a close fight is partly luck; how the fight went is less
    so, and with only a few thousand bouts the less noisy target fits better.
    Only the labels of *training* bouts are touched.
    """

    features: tuple[str, ...]
    l2: float = 30.0
    half_life_years: float | None = None
    performance_weight: float = 0.0
    scale_: np.ndarray = field(default=None, repr=False)
    coef_: np.ndarray = field(default=None, repr=False)   # per standardised feature

    def fit(self, table: FeatureTable, rows: np.ndarray) -> None:
        x = table.diff_columns(self.features)[rows]
        self.scale_ = np.sqrt((x**2).mean(axis=0))
        self.scale_[self.scale_ == 0] = 1.0
        weights = None
        if self.half_life_years:
            days = table.days[rows]
            age_years = (days.max() - days).astype(float) / 365.25
            weights = 0.5 ** (age_years / self.half_life_years)
        y = table.y[rows]
        if self.performance_weight:
            score = table.performance[rows]
            soft = (1 - self.performance_weight) * y + self.performance_weight * score
            y = np.where(np.isnan(score), y, soft)
        self.coef_ = fit_logistic(x / self.scale_, y, l2=self.l2, weights=weights)

    def predict_logit(self, table: FeatureTable, rows: np.ndarray) -> np.ndarray:
        return self.contributions(table.diff_columns(self.features)[rows]).sum(axis=1)

    def contributions(self, x: np.ndarray) -> np.ndarray:
        """Per-feature additive contributions to the log-odds, one row per bout."""
        return (np.atleast_2d(x) / self.scale_) * self.coef_


# ── gradient-boosted trees ───────────────────────────────────────────────────

_GBM_DEFAULTS = {
    "objective": "binary",
    "learning_rate": 0.03,
    "num_leaves": 8,
    "max_depth": 3,
    "min_child_samples": 40,
    "subsample": 0.8,
    "subsample_freq": 1,
    "colsample_bytree": 0.5,
    "reg_lambda": 5.0,
    "verbosity": -1,
    "seed": 0,
    "deterministic": True,
    "force_row_wise": True,
    "num_threads": 8,
}


@dataclass
class GbmModel:
    """LightGBM on [antisymmetric inputs, symmetric context], both orientations.

    The number of trees is fixed in advance (chosen on the development window
    by walk-forward), never by early stopping on the data being scored.
    """

    features: tuple[str, ...]
    context: tuple[str, ...] = ()
    n_trees: int = 300
    params: dict = field(default_factory=dict)
    booster_: object = field(default=None, repr=False)

    def _design(self, table: FeatureTable, rows: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
        d = table.diff_columns(self.features)[rows]
        s = table.context_columns(self.context)[rows] if self.context else np.empty((len(rows), 0))
        return np.hstack([d, s]), np.hstack([-d, s])

    def fit(self, table: FeatureTable, rows: np.ndarray) -> None:
        import lightgbm as lgb

        forward, mirrored = self._design(table, rows)
        y = table.y[rows]
        data = lgb.Dataset(np.vstack([forward, mirrored]), label=np.concatenate([y, 1 - y]),
                           feature_name=list(self.features + self.context))
        self.booster_ = lgb.train({**_GBM_DEFAULTS, **self.params}, data,
                                  num_boost_round=self.n_trees)

    def predict_logit(self, table: FeatureTable, rows: np.ndarray) -> np.ndarray:
        forward, mirrored = self._design(table, rows)
        raw = self.booster_.predict(np.vstack([forward, mirrored]), raw_score=True)
        return (raw[: len(rows)] - raw[len(rows):]) / 2

    def contributions(self, diff_row: np.ndarray, context_row: np.ndarray) -> np.ndarray:
        """Antisymmetrised TreeSHAP contributions for one bout (features then context)."""
        forward = np.concatenate([diff_row, context_row])[None, :]
        mirrored = np.concatenate([-diff_row, context_row])[None, :]
        shap = self.booster_.predict(np.vstack([forward, mirrored]), pred_contrib=True)
        return (shap[0, :-1] - shap[1, :-1]) / 2


# ── calibration and stacking ─────────────────────────────────────────────────


@dataclass
class LogitBlend:
    """log-odds = Σ wₖ · (member k's log-odds); no intercept, so still symmetric."""

    l2: float = 1e-3
    weights_: np.ndarray = field(default=None, repr=False)

    def fit(self, member_logits: np.ndarray, y: np.ndarray) -> None:
        self.weights_ = fit_logistic(member_logits, y, l2=self.l2)

    def predict_logit(self, member_logits: np.ndarray) -> np.ndarray:
        return member_logits @ self.weights_
