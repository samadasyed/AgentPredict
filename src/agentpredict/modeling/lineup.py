"""The models we actually run, and the dates that govern how they are judged.

One place defines the production model and the comparison models, so the
backtest, the training command, the research scripts and the documentation
cannot drift apart. Every choice here was made on bouts before
:data:`BLIND_FROM` (see docs/EXPERIMENTS.md, E-003 to E-006).
"""

from __future__ import annotations

from datetime import date

from agentpredict.modeling.features import CONTEXT_FEATURES, DIFF_FEATURES
from agentpredict.modeling.models import EloModel, GbmModel, GlickoModel, LogisticModel, Model

__all__ = [
    "FIRST_FOLD",
    "SCORE_FROM",
    "BLIND_FROM",
    "BLIND_THROUGH",
    "REFIT_MONTHS",
    "PRODUCTION_MODEL",
    "PRODUCTION_FEATURES",
    "PRODUCTION_L2",
    "MARKET",
    "production_model",
    "headline_models",
    "HEADLINE_BLENDS",
    "STORED_MODELS",
    "FEATURE_GROUPS",
]

# Walk-forward calendar. Models are first fitted for 2008 so that second-level
# models (calibration, stacking) have four years of out-of-sample forecasts
# behind them by the time scoring starts.
FIRST_FOLD = date(2008, 1, 1)
SCORE_FROM = date(2012, 1, 1)
REFIT_MONTHS = 12
# Everything from this date on is the blind test: never used to choose a
# feature, a hyper-parameter, or a model.
BLIND_FROM = date(2025, 1, 1)
# The last event in the database when the blind test was run. Later bouts are
# forecast and stored like any others, but the published blind-test numbers
# are for BLIND_FROM..BLIND_THROUGH and are never recomputed on a longer window.
BLIND_THROUGH = date(2026, 11, 21)

PRODUCTION_MODEL = "model/logistic-v1"
MARKET = "market/close"

# The production inputs: differences (fighter A minus fighter B) of 29 as-of
# quantities. Families that did not improve the walk-forward score on the
# development window — win/finish records, streaks and form, layoff, stance,
# weight-class moves, strength of schedule, career-long and opponent-adjusted
# rates, style mix, interaction terms — are built by the feature pass but
# left out here. See E-004.
FEATURE_GROUPS: dict[str, tuple[str, ...]] = {
    "Ratings": ("d_elo", "d_glicko", "d_glicko_rd", "d_perf"),
    "UFC experience": ("d_log_bouts", "d_debut", "d_log_minutes", "d_log_five_round_bouts",
                       "d_log_title_bouts", "d_years_in_ufc"),
    "Age": ("d_age", "d_age_sq", "d_age_over_34"),
    "Reach and height": ("d_reach", "d_height"),
    "Striking": ("d_w_slpm", "d_w_sapm", "d_w_sig_acc", "d_w_sig_acc_against",
                 "d_w_kd_p15", "d_w_kd_abs_p15"),
    "Grappling": ("d_w_td_p15", "d_w_td_abs_p15", "d_w_td_acc", "d_w_td_acc_against",
                  "d_w_sub_p15", "d_w_sub_abs_p15", "d_w_ctrl_share", "d_w_ctrl_abs_share"),
}
PRODUCTION_FEATURES: tuple[str, ...] = tuple(
    name for group in FEATURE_GROUPS.values() for name in group)
PRODUCTION_L2 = 100.0

assert set(PRODUCTION_FEATURES) <= set(DIFF_FEATURES)


def production_model() -> LogisticModel:
    """A fresh, unfitted copy of the production model."""
    return LogisticModel(PRODUCTION_FEATURES, l2=PRODUCTION_L2)


def headline_models() -> dict[str, Model]:
    """Every first-level model the backtest runs, keyed by its stored name."""
    return {
        "model/elo": EloModel(),
        "model/glicko": GlickoModel(),
        PRODUCTION_MODEL: production_model(),
        "model/gbm": GbmModel(DIFF_FEATURES, CONTEXT_FEATURES, n_trees=300),
    }


# Second-level models, fitted on earlier out-of-sample forecasts only.
HEADLINE_BLENDS: dict[str, tuple[str, ...]] = {
    "model/logistic-v1+cal": (PRODUCTION_MODEL,),          # a calibration slope
    "model/stack": (PRODUCTION_MODEL, "model/gbm"),        # logistic + trees
}

# What `ap backtest` writes to backtest_forecasts (the market row is added
# separately where a price exists).
STORED_MODELS: tuple[str, ...] = ("model/elo", "model/glicko", PRODUCTION_MODEL, "model/gbm",
                                  "model/stack")
