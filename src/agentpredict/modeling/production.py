"""The production path: train the model, save it, forecast a matchup.

* :func:`train` fits the production model (see
  :mod:`agentpredict.modeling.lineup`) on every decisive bout before a cut-off
  and returns an :class:`Artifact` — plain numbers, no pickled code.
* :func:`save` / :func:`load` / :func:`load_latest` keep artifacts as JSON
  under ``<data_dir>/models/``. Training is deterministic, so the same
  database and cut-off always give a byte-identical file.
* :func:`forecast_matchup` gives P(A beats B) for any two fighters on a date,
  from the fighters' state built only from bouts **before** that date, with a
  breakdown of what moved the number.

This module never writes to the forecast ledger; publishing a forecast is the
caller's decision.
"""

from __future__ import annotations

import json
import math
import sqlite3
from dataclasses import asdict, dataclass, field
from datetime import date
from pathlib import Path

import numpy as np

from agentpredict.evaluation import metrics
from agentpredict.modeling import features as F
from agentpredict.modeling import lineup
from agentpredict.modeling.backtest import make_folds, walk_forward
from agentpredict.modeling.dataset import load_bouts

__all__ = [
    "Artifact",
    "Factor",
    "MatchupForecast",
    "train",
    "save",
    "load",
    "load_latest",
    "forecast_matchup",
]

# ── the artifact ─────────────────────────────────────────────────────────────


@dataclass(frozen=True)
class Artifact:
    model: str                      # e.g. 'model/logistic-v1'
    trained_through: str            # ISO date of the last day whose bouts were used
    features: tuple[str, ...]
    scale: tuple[float, ...]        # each input is divided by this …
    coef: tuple[float, ...]         # … and multiplied by this, giving log-odds
    l2: float
    n_train: int
    feature_config: dict
    metrics: dict

    @property
    def filename(self) -> str:
        return f"{self.model.split('/')[-1]}_{self.trained_through}.json"

    def log_odds_contributions(self, x: np.ndarray) -> np.ndarray:
        return x / np.array(self.scale) * np.array(self.coef)


def _config_dict(config: F.FeatureConfig) -> dict:
    return json.loads(json.dumps(asdict(config), sort_keys=True))


def train(conn: sqlite3.Connection, cutoff: date | None = None) -> Artifact:
    """Fit the production model on decisive bouts dated before ``cutoff``.

    With no cut-off, every completed bout is used. The artifact also records
    how the same recipe scored out-of-sample in a walk-forward over its own
    training window, so a model file always carries honest evidence with it.
    """
    bouts = load_bouts(conn, until=cutoff)
    if not bouts:
        raise ValueError("no completed bouts to train on")
    config = F.FeatureConfig()
    table = F.build_feature_table(bouts, F.load_fighter_attributes(conn),
                                  F.load_fight_stats(conn), config)
    rows = np.flatnonzero(table.decisive)
    model = lineup.production_model()
    model.fit(table, rows)

    y = table.y[rows]
    fitted = 1 / (1 + np.exp(-model.predict_logit(table, rows)))
    report = {"in_sample": _scores(y, fitted)}
    folds = make_folds(lineup.FIRST_FOLD, bouts[-1].day, months=lineup.REFIT_MONTHS)
    out = walk_forward(table, {"m": lineup.production_model()}, folds)
    prob = out.prob("m")
    scored = (table.decisive & (table.days >= np.datetime64(lineup.SCORE_FROM))
              & ~np.isnan(prob))
    if scored.any():
        report["walk_forward"] = {
            "from": lineup.SCORE_FROM.isoformat(), "refit_months": lineup.REFIT_MONTHS,
            **_scores(table.y[scored], prob[scored])}
    return Artifact(
        model=lineup.PRODUCTION_MODEL,
        trained_through=bouts[-1].day.isoformat(),
        features=tuple(model.features),
        scale=tuple(float(v) for v in model.scale_),
        coef=tuple(float(v) for v in model.coef_),
        l2=model.l2,
        n_train=int(len(rows)),
        feature_config=_config_dict(config),
        metrics=report,
    )


def _scores(y: np.ndarray, p: np.ndarray) -> dict:
    return {"n": int(len(y)), "log_loss": round(metrics.log_loss(y, p), 6),
            "brier": round(metrics.brier_score(y, p), 6),
            "accuracy": round(metrics.accuracy(y, p), 6)}


def save(artifact: Artifact, models_dir: Path | str) -> Path:
    path = Path(models_dir) / artifact.filename
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(asdict(artifact), indent=2, sort_keys=True) + "\n",
                    encoding="utf-8")
    return path


def load(path: Path | str) -> Artifact:
    raw = json.loads(Path(path).read_text(encoding="utf-8"))
    for key in ("features", "scale", "coef"):
        raw[key] = tuple(raw[key])
    return Artifact(**raw)


def load_latest(models_dir: Path | str, model: str = lineup.PRODUCTION_MODEL) -> Artifact:
    """The artifact of ``model`` with the latest training cut-off."""
    stem = model.split("/")[-1]
    paths = sorted(Path(models_dir).glob(f"{stem}_*.json"))
    if not paths:
        raise FileNotFoundError(
            f"no {stem} artifact under {models_dir}; run `ap train` first")
    return load(paths[-1])   # ISO dates sort chronologically


# ── forecasting a matchup ────────────────────────────────────────────────────

# How each model input is described to a reader: (label, per-fighter key, digits).
_LABELS = {
    "d_elo": ("Elo rating (results only)", "elo", 0),
    "d_glicko": ("Glicko rating", "glicko", 0),
    "d_glicko_rd": ("Rating uncertainty (RD)", "glicko_rd", 0),
    "d_perf": ("Performance rating (how bouts went, not just who won)", "perf", 0),
    "d_log_bouts": ("UFC bouts (log scale)", "log_bouts", 2),
    "d_debut": ("UFC debut", "debut", 0),
    "d_log_minutes": ("UFC cage time (log minutes)", "log_minutes", 2),
    "d_log_five_round_bouts": ("Five-round bouts (log scale)", "log_five_round_bouts", 2),
    "d_log_title_bouts": ("Title bouts (log scale)", "log_title_bouts", 2),
    "d_years_in_ufc": ("Years since UFC debut", "years_in_ufc", 1),
    "d_age": ("Age", "age", 1),
    "d_age_sq": ("Distance from age 30 (squared)", "age_sq", 2),
    "d_age_over_34": ("Years past 34", "age_over_34", 1),
    "d_reach": ("Reach (in)", "reach", 1),
    "d_height": ("Height (in)", "height", 1),
    "d_w_slpm": ("Sig. strikes landed / min", "w_slpm", 2),
    "d_w_sapm": ("Sig. strikes absorbed / min", "w_sapm", 2),
    "d_w_sig_acc": ("Sig. strike accuracy", "w_sig_acc", 3),
    "d_w_sig_acc_against": ("Opponents' sig. strike accuracy", "w_sig_acc_against", 3),
    "d_w_kd_p15": ("Knockdowns scored / 15 min", "w_kd_p15", 2),
    "d_w_kd_abs_p15": ("Knockdowns suffered / 15 min", "w_kd_abs_p15", 2),
    "d_w_td_p15": ("Takedowns landed / 15 min", "w_td_p15", 2),
    "d_w_td_abs_p15": ("Takedowns conceded / 15 min", "w_td_abs_p15", 2),
    "d_w_td_acc": ("Takedown accuracy", "w_td_acc", 3),
    "d_w_td_acc_against": ("Opponents' takedown accuracy", "w_td_acc_against", 3),
    "d_w_sub_p15": ("Submission attempts / 15 min", "w_sub_p15", 2),
    "d_w_sub_abs_p15": ("Submission attempts faced / 15 min", "w_sub_abs_p15", 2),
    "d_w_ctrl_share": ("Share of time in control", "w_ctrl_share", 3),
    "d_w_ctrl_abs_share": ("Share of time being controlled", "w_ctrl_abs_share", 3),
}
_FI = {name: i for i, name in enumerate(F.FIGHTER_FEATURES)}
_DI = {name: i for i, name in enumerate(F.DIFF_FEATURES)}


@dataclass(frozen=True)
class Factor:
    """One family of inputs and what it did to the forecast.

    ``log_odds`` is signed from fighter A's side: positive pushes toward A.
    ``inputs`` lists the family's individual inputs, largest effect first; the
    ``a`` / ``b`` values are the (shrunk, as-of) numbers the model used.
    """

    name: str
    log_odds: float
    favours: str            # 'a' | 'b' | 'neither'
    inputs: list[dict]


@dataclass(frozen=True)
class MatchupForecast:
    fighter_a_id: int
    fighter_b_id: int
    on: str
    prob_a: float
    prob_b: float
    log_odds_a: float
    model: str
    trained_through: str
    weight_class: str | None
    scheduled_rounds: int
    is_title_fight: bool
    factors: list[Factor]              # largest absolute effect first; they sum to log_odds_a
    fighter_a: dict                    # as-of facts with sample sizes (FeatureBuilder.profile)
    fighter_b: dict
    notes: list[str] = field(default_factory=list)

    def as_dict(self) -> dict:
        return asdict(self)


_state_cache: dict[tuple, F.FeatureBuilder] = {}


def _state(conn: sqlite3.Connection, on: date) -> F.FeatureBuilder:
    """Fighter state from all completed bouts before ``on`` (cached per data version)."""
    database = conn.execute("PRAGMA database_list").fetchone()[2]
    version = tuple(conn.execute(
        """SELECT COUNT(*), COALESCE(MAX(f.updated_at), ''),
                  (SELECT COUNT(*) FROM fight_round_stats),
                  (SELECT COALESCE(MAX(updated_at), '') FROM fighters)
           FROM fights f JOIN events e USING (event_id)
           WHERE f.status = 'completed' AND e.event_date < ?""", (on.isoformat(),)).fetchone())
    key = (database, on, version)
    if key not in _state_cache:
        _state_cache.clear()   # keep one state: a card is forecast for one date at a time
        _state_cache[key] = F.build_state(
            load_bouts(conn, until=on), F.load_fighter_attributes(conn), F.load_fight_stats(conn))
    return _state_cache[key]


def _last_weight_class(conn: sqlite3.Connection, fighter_id: int, on: date) -> str | None:
    row = conn.execute(
        """SELECT f.weight_class FROM fights f JOIN events e USING (event_id)
           WHERE f.status = 'completed' AND e.event_date < ?
             AND (f.fighter_a_id = ? OR f.fighter_b_id = ?)
           ORDER BY e.event_date DESC, f.fight_id DESC LIMIT 1""",
        (on.isoformat(), fighter_id, fighter_id)).fetchone()
    return row[0] if row else None


def forecast_matchup(
    conn: sqlite3.Connection,
    fighter_a_id: int,
    fighter_b_id: int,
    on: date,
    *,
    scheduled_rounds: int = 3,
    is_title_fight: bool = False,
    weight_class: str | None = None,
    artifact: Artifact | None = None,
) -> MatchupForecast:
    """P(fighter A beats fighter B) on ``on``, given the bout has a winner.

    Only bouts dated strictly before ``on`` inform the fighters' state. The
    result is exactly antisymmetric: swapping A and B gives ``1 − prob_a``.
    ``weight_class`` defaults to the division both fighters last fought in
    (it only sets which division average small samples are shrunk toward).
    ``artifact`` defaults to the latest one under ``<data_dir>/models/``.
    """
    if fighter_a_id == fighter_b_id:
        raise ValueError("a fighter cannot be matched against themselves")
    for fighter_id in (fighter_a_id, fighter_b_id):
        if not conn.execute("SELECT 1 FROM fighters WHERE fighter_id = ?",
                            (fighter_id,)).fetchone():
            raise LookupError(f"unknown fighter_id {fighter_id}")
    if artifact is None:
        from agentpredict.config import load_settings
        artifact = load_latest(load_settings().models_dir)
    if artifact.feature_config != _config_dict(F.FeatureConfig()):
        raise RuntimeError(
            f"{artifact.filename} was trained with different feature settings than this "
            "code builds; run `ap train` again")

    notes = []
    if weight_class is None:
        last = {_last_weight_class(conn, f, on) for f in (fighter_a_id, fighter_b_id)} - {None}
        weight_class = last.pop() if len(last) == 1 else None
        if weight_class is None:
            notes.append("No single division could be inferred; small samples are shrunk "
                         "toward the all-division average.")
    builder = _state(conn, on)
    matchup = F.Matchup(
        fighter_a_id, fighter_b_id, on, weight_class,
        "F" if (weight_class or "").startswith("Women's") else "M",
        is_title_fight, scheduled_rounds)
    vec_a, vec_b, diff, _ = builder.features(matchup)
    x = diff[[_DI[name] for name in artifact.features]]
    contributions = artifact.log_odds_contributions(x)
    log_odds = float(contributions.sum())
    # Computed from the favourite's side so that swapping the fighters gives
    # exactly 1 − prob_a, not merely something within rounding of it.
    favourite = 1 / (1 + math.exp(-abs(log_odds)))
    prob_a = favourite if log_odds >= 0 else 1 - favourite

    by_feature = dict(zip(artifact.features, contributions, strict=True))
    factors = []
    for group, names in lineup.FEATURE_GROUPS.items():
        inputs = []
        for name in names:
            if name not in by_feature:
                continue
            label, key, digits = _LABELS[name]
            inputs.append({
                "input": name, "label": label,
                "a": _clean(vec_a[_FI[key]], digits), "b": _clean(vec_b[_FI[key]], digits),
                "log_odds": round(float(by_feature[name]), 4)})
        inputs.sort(key=lambda item: -abs(item["log_odds"]))
        total = float(sum(by_feature[name] for name in names if name in by_feature))
        factors.append(Factor(group, round(total, 4), _favours(total), inputs))
    factors.sort(key=lambda factor: -abs(factor.log_odds))

    profile_a, profile_b = builder.profile(fighter_a_id, on), builder.profile(fighter_b_id, on)
    for side, profile in (("A", profile_a), ("B", profile_b)):
        if profile["ufc_bouts"] == 0:
            notes.append(f"Fighter {side} has no UFC bouts in our data: the forecast rests on "
                         "age, reach and height alone and is close to a coin flip by design.")
        elif profile["ufc_bouts"] < 3:
            notes.append(f"Fighter {side} has only {profile['ufc_bouts']} UFC bout(s): their "
                         "statistics are mostly the division average.")
        if profile["age"] is None:
            notes.append(f"Fighter {side}'s date of birth is unknown: age is ignored.")
    if on <= date.fromisoformat(artifact.trained_through):
        notes.append("Retrospective: the model was trained on bouts from on or after this "
                     "date, so this is not an out-of-sample forecast.")

    return MatchupForecast(
        fighter_a_id=fighter_a_id, fighter_b_id=fighter_b_id, on=on.isoformat(),
        prob_a=prob_a, prob_b=1 - prob_a, log_odds_a=log_odds,
        model=artifact.model, trained_through=artifact.trained_through,
        weight_class=weight_class, scheduled_rounds=scheduled_rounds,
        is_title_fight=is_title_fight, factors=factors,
        fighter_a=profile_a, fighter_b=profile_b, notes=notes)


def _favours(log_odds: float) -> str:
    if abs(log_odds) < 5e-5:
        return "neither"
    return "a" if log_odds > 0 else "b"


def _clean(value: float, digits: int) -> float | None:
    return None if math.isnan(value) else round(float(value), digits)
