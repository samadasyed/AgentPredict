"""How a bout ends: knockout, submission, or the judges.

The win-probability model answers *who*. This one answers *how, given who*:
a three-class multinomial logistic regression for P(method | winner, loser),
fitted on past decisive bouts described from the winner's side. The two are
combined by the law of total probability:

    P(A wins by KO) = P(A wins) · P(KO | A beats B)
    P(goes the distance) = P(A wins)·P(DEC | A beats B) + P(B wins)·P(DEC | B beats A)

Because each bout is described as (winner, loser) rather than (A, B), listing
order cannot matter: swapping the fighters just swaps which conditional
distribution belongs to whom.

Inputs are the same as-of quantities the win model uses (see
:mod:`agentpredict.modeling.features`), so the leakage guarantees carry over.
"""

from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np

from agentpredict.modeling.features import CONTEXT_FEATURES, FIGHTER_FEATURES, FeatureTable

__all__ = [
    "METHODS",
    "method_class",
    "method_classes",
    "MethodModel",
    "outcome_probabilities",
    "WINNER_FEATURES",
    "LOSER_FEATURES",
    "BOUT_FEATURES",
]

METHODS = ("KO/TKO", "SUB", "DEC")
_CLASS = {"KO/TKO": 0, "DOC": 0, "SUB": 1, "U-DEC": 2, "S-DEC": 2, "M-DEC": 2}

# What the eventual winner brings, what the eventual loser concedes, and the
# bout itself. Chosen on bouts before 2025 (docs/EXPERIMENTS.md, E-010).
WINNER_FEATURES = ("ko_win_rate", "sub_win_rate", "dec_win_rate", "w_kd_p15", "w_sub_p15",
                   "w_td_p15", "w_slpm", "w_ctrl_share", "log_bouts", "age")
LOSER_FEATURES = ("ko_loss_rate", "sub_loss_rate", "dec_loss_rate", "w_kd_abs_p15",
                  "w_sub_abs_p15", "w_td_abs_p15", "w_sapm", "log_bouts", "age")
BOUT_FEATURES = ("s_weight_limit", "s_female", "s_five_rounds")

_FI = {name: i for i, name in enumerate(FIGHTER_FEATURES)}
_CI = {name: i for i, name in enumerate(CONTEXT_FEATURES)}


def method_class(method: str | None) -> int | None:
    """Index into :data:`METHODS`, or None for endings that are none of the three.

    A doctor's stoppage counts as a TKO, which is how it is scored. A
    disqualification says nothing about how fights between these two end.
    """
    return _CLASS.get(method or "")


def method_classes(table: FeatureTable) -> np.ndarray:
    """Per bout: the class index, or -1 (no winner, or an unclassifiable ending)."""
    classes = [method_class(b.method) if b.decisive else None for b in table.bouts]
    return np.array([-1 if c is None else c for c in classes])


@dataclass
class MethodModel:
    """P(method | winner, loser) by ridge-penalised multinomial logistic regression.

    ``winner`` / ``loser`` / ``bout`` name the inputs; with all three empty
    the model is the training base rate. ``c`` is scikit-learn's inverse
    penalty strength on standardised inputs. Missing inputs (an unknown age)
    are replaced by the training mean.

    ``window_years`` keeps only the most recent years of the training rows.
    How fights end has drifted a great deal (23% of UFC bouts went to the
    judges before 2005, about half do now), and a model fitted on all of
    history blames that drift on whatever else rose over the same years,
    then over-forecasts decisions by about three points. Eight recent years
    reduce the bias and score better on every measure; they do not remove it
    (E-010).
    """

    winner: tuple[str, ...] = WINNER_FEATURES
    loser: tuple[str, ...] = LOSER_FEATURES
    bout: tuple[str, ...] = BOUT_FEATURES
    c: float = 0.01
    window_years: float | None = 8.0
    mean_: np.ndarray = field(default=None, repr=False)
    scale_: np.ndarray = field(default=None, repr=False)
    coef_: np.ndarray = field(default=None, repr=False)        # (3, n_inputs)
    intercept_: np.ndarray = field(default=None, repr=False)   # (3,)

    def _inputs(self, table: FeatureTable, rows: np.ndarray, winner_is_a: np.ndarray) -> np.ndarray:
        a, b = table.fighter_a[rows], table.fighter_b[rows]
        flip = ~np.asarray(winner_is_a, dtype=bool)
        winner = np.where(flip[:, None], b, a)[:, [_FI[n] for n in self.winner]]
        loser = np.where(flip[:, None], a, b)[:, [_FI[n] for n in self.loser]]
        bout = table.context[rows][:, [_CI[n] for n in self.bout]]
        return np.column_stack([winner, loser, bout])

    def _standardise(self, x: np.ndarray) -> np.ndarray:
        x = np.where(np.isnan(x), self.mean_, x)
        return (x - self.mean_) / self.scale_

    def fit(self, table: FeatureTable, rows: np.ndarray) -> None:
        """Fit on ``rows``; bouts without a winner or a classifiable method are skipped."""
        classes = method_classes(table)[rows]
        keep = classes >= 0
        rows, classes = np.asarray(rows)[keep], classes[keep]
        if self.window_years is not None:
            days = table.days[rows]
            recent = days >= days.max() - np.timedelta64(round(self.window_years * 365.25), "D")
            rows, classes = rows[recent], classes[recent]
        x = self._inputs(table, rows, table.y[rows] == 1)
        counts = np.bincount(classes, minlength=3).astype(float)
        if x.shape[1] == 0:
            self.mean_, self.scale_ = np.zeros(0), np.ones(0)
            self.coef_ = np.zeros((3, 0))
            self.intercept_ = np.log((counts + 1) / (counts.sum() + 3))
            return
        from sklearn.linear_model import LogisticRegression

        self.mean_ = np.nan_to_num(np.nanmean(x, axis=0))
        centred = np.where(np.isnan(x), self.mean_, x) - self.mean_
        self.scale_ = np.where(centred.std(axis=0) > 0, centred.std(axis=0), 1.0)
        fitted = LogisticRegression(C=self.c, max_iter=2000, tol=1e-8).fit(
            centred / self.scale_, classes)
        self.coef_, self.intercept_ = fitted.coef_, fitted.intercept_

    def _given(self, table: FeatureTable, rows: np.ndarray, winner_is_a: bool) -> np.ndarray:
        x = self._standardise(self._inputs(table, rows, np.full(len(rows), winner_is_a)))
        z = x @ self.coef_.T + self.intercept_
        z -= z.max(axis=1, keepdims=True)
        p = np.exp(z)
        return p / p.sum(axis=1, keepdims=True)

    def predict(self, table: FeatureTable, rows: np.ndarray) -> np.ndarray:
        """Shape (len(rows), 2, 3): P(method | A wins) and P(method | B wins)."""
        rows = np.asarray(rows)
        return np.stack([self._given(table, rows, True), self._given(table, rows, False)], axis=1)


def outcome_probabilities(prob_a: np.ndarray, given: np.ndarray) -> np.ndarray:
    """Six joint probabilities per bout: A by KO, SUB, DEC, then B by KO, SUB, DEC."""
    prob_a = np.asarray(prob_a, dtype=float)[:, None]
    return np.concatenate([prob_a * given[:, 0, :], (1 - prob_a) * given[:, 1, :]], axis=1)
