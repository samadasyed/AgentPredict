"""Leak-free pre-fight features, built in one chronological pass.

The builder keeps a running state per fighter (record, ratings, striking and
grappling totals) and walks the bouts in date order. For every *day* it first
emits the features of all that day's bouts from the state as it stood the
night before, and only then folds that day's results and statistics into the
state. So a feature can only ever depend on bouts from strictly earlier dates:
two bouts on the same card — or two rounds of a 1990s one-night tournament —
never see each other.

Two functions touch a bout, and they are deliberately separate:

* :meth:`FeatureBuilder.features` takes a :class:`Matchup` — who, when, at
  what weight, how many rounds. A ``Matchup`` has no outcome, method, or
  duration, so the features *cannot* read them.
* :meth:`FeatureBuilder.update` takes the finished bout and its statistics.

Symmetry. Each fighter gets one vector of as-of features; the model inputs are
the *differences* A − B (plus a few explicitly antisymmetric interactions) and
a handful of symmetric context features. Swapping A and B negates the first
group and leaves the second unchanged, which is what lets the models guarantee
P(A beats B) = 1 − P(B beats A). Listing order (the corner) is never an input.

Missing values. A fighter's static attributes (date of birth, reach, height,
stance) come from a *current* profile snapshot, and profiles are more complete
for fighters who lasted — so "is the attribute present" is information from
the future. When either fighter lacks an attribute the difference is set to
exactly zero and no missingness indicator is emitted. Debutants are different:
"has no UFC bouts yet" is known before the fight and gets an explicit flag.

Small samples. Per-minute and per-attempt rates are shrunk toward the running
average of the bout's division (itself computed only from earlier bouts) with
a weight worth ``prior_fights`` typical bouts.
"""

from __future__ import annotations

import math
import sqlite3
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from datetime import date
from itertools import groupby

import numpy as np

from agentpredict.modeling.dataset import BoutRow
from agentpredict.ratings.elo import Bout, EloConfig, EloSystem
from agentpredict.ratings.glicko import GlickoConfig, GlickoSystem

__all__ = [
    "DECISION_SCORES",
    "FeatureConfig",
    "FighterAttributes",
    "Matchup",
    "FeatureBuilder",
    "FeatureTable",
    "build_feature_table",
    "build_state",
    "load_fighter_attributes",
    "load_fight_stats",
    "weight_limit",
    "FIGHTER_FEATURES",
    "DIFF_FEATURES",
    "CONTEXT_FEATURES",
]

# ── inputs ───────────────────────────────────────────────────────────────────


@dataclass(frozen=True)
class FighterAttributes:
    date_of_birth: date | None = None
    height_in: float | None = None
    reach_in: float | None = None
    stance: str | None = None


@dataclass(frozen=True)
class Matchup:
    """Everything about a bout that is known before the opening bell."""

    fighter_a: int
    fighter_b: int
    day: date
    weight_class: str | None = None
    gender: str | None = None
    is_title_fight: bool = False
    scheduled_rounds: int | None = 3

    @classmethod
    def of(cls, bout: BoutRow) -> Matchup:
        return cls(bout.fighter_a, bout.fighter_b, bout.day, bout.weight_class, bout.gender,
                   bout.is_title_fight, bout.scheduled_rounds)


def load_fighter_attributes(conn: sqlite3.Connection) -> dict[int, FighterAttributes]:
    return {
        row[0]: FighterAttributes(
            date.fromisoformat(row[1]) if row[1] else None, row[2], row[3], row[4])
        for row in conn.execute(
            "SELECT fighter_id, date_of_birth, height_in, reach_in, stance FROM fighters")
    }


# Per-fighter fight totals as read from fight_round_stats, in this order.
_RAW = ("sig_l", "sig_a", "kd", "td_l", "td_a", "sub", "ctrl", "ctrl_tracked",
        "head_l", "body_l", "leg_l", "dist_l", "clinch_l", "ground_l")
_R = {name: i for i, name in enumerate(_RAW)}


def load_fight_stats(conn: sqlite3.Connection) -> dict[int, dict[int, np.ndarray]]:
    """Fight totals per fighter: ``{fight_id: {fighter_id: totals}}``.

    Only :meth:`FeatureBuilder.update` consumes these, i.e. after the bout's
    own features have been emitted.
    """
    out: dict[int, dict[int, np.ndarray]] = {}
    for row in conn.execute(
        """SELECT fight_id, fighter_id,
                  SUM(sig_landed), SUM(sig_attempted), SUM(knockdowns), SUM(td_landed),
                  SUM(td_attempted), SUM(sub_attempts), COALESCE(SUM(control_s), 0),
                  COUNT(control_s) = COUNT(*), SUM(head_landed), SUM(body_landed),
                  SUM(leg_landed), SUM(distance_landed), SUM(clinch_landed), SUM(ground_landed)
           FROM fight_round_stats GROUP BY fight_id, fighter_id"""
    ):
        out.setdefault(row[0], {})[row[1]] = np.array(row[2:], dtype=float)
    return out


# ── divisions ────────────────────────────────────────────────────────────────

_LIMITS = {
    "Strawweight": 115, "Flyweight": 125, "Bantamweight": 135, "Featherweight": 145,
    "Lightweight": 155, "Welterweight": 170, "Middleweight": 185, "Light Heavyweight": 205,
    "Heavyweight": 265,
}


def weight_limit(weight_class: str | None) -> float | None:
    """Upper limit in pounds of a standard division; None for catch/open weight."""
    if not weight_class:
        return None
    return _LIMITS.get(weight_class.removeprefix("Women's "))


# ── the per-fight stat vector and the rates derived from it ──────────────────

# One fighter's view of one bout; "o_" is the opponent's number in that bout.
_STATS = ("minutes", "sig_l", "sig_a", "o_sig_l", "o_sig_a", "kd", "o_kd", "td_l", "td_a",
          "o_td_l", "o_td_a", "sub", "o_sub", "ctrl_min", "ctrl", "o_ctrl", "head_l",
          "o_head_l", "leg_l", "dist_l", "ground_l")
_S = {name: i for i, name in enumerate(_STATS)}

# (name, numerator, denominator, scale, mirror). The mirror is the rate on the
# opponent's side that says what they usually concede — e.g. my strikes landed
# per minute are judged against my opponent's strikes absorbed per minute.
_RATES = (
    ("slpm", "sig_l", "minutes", 1.0, "sapm"),
    ("sapm", "o_sig_l", "minutes", 1.0, "slpm"),
    ("sig_acc", "sig_l", "sig_a", 1.0, "sig_acc_against"),
    ("sig_acc_against", "o_sig_l", "o_sig_a", 1.0, "sig_acc"),
    ("kd_p15", "kd", "minutes", 15.0, "kd_abs_p15"),
    ("kd_abs_p15", "o_kd", "minutes", 15.0, "kd_p15"),
    ("td_p15", "td_l", "minutes", 15.0, "td_abs_p15"),
    ("td_abs_p15", "o_td_l", "minutes", 15.0, "td_p15"),
    ("td_acc", "td_l", "td_a", 1.0, "td_acc_against"),
    ("td_acc_against", "o_td_l", "o_td_a", 1.0, "td_acc"),
    ("sub_p15", "sub", "minutes", 15.0, "sub_abs_p15"),
    ("sub_abs_p15", "o_sub", "minutes", 15.0, "sub_p15"),
    ("ctrl_share", "ctrl", "ctrl_min", 1 / 60, "ctrl_abs_share"),
    ("ctrl_abs_share", "o_ctrl", "ctrl_min", 1 / 60, "ctrl_share"),
    ("sig_att_pm", "sig_a", "minutes", 1.0, None),
    ("td_att_p15", "td_a", "minutes", 15.0, None),
    ("head_share", "head_l", "sig_l", 1.0, None),
    ("dist_share", "dist_l", "sig_l", 1.0, None),
    ("ground_pm", "ground_l", "minutes", 1.0, None),
    ("leg_pm", "leg_l", "minutes", 1.0, None),
    ("kd_per_100_head", "kd", "head_l", 100.0, None),
    ("kd_abs_per_100_head", "o_kd", "o_head_l", 100.0, None),
)
_RATE_NAMES = tuple(r[0] for r in _RATES)
_NUM = np.array([_S[r[1]] for r in _RATES])
_DEN = np.array([_S[r[2]] for r in _RATES])
_SCALE = np.array([r[3] for r in _RATES])
_ADJ = np.array([i for i, r in enumerate(_RATES) if r[4]])            # rates with a mirror
_ADJ_MIRROR = np.array([_RATE_NAMES.index(r[4]) for r in _RATES if r[4]])
_ADJ_NAMES = tuple(_RATE_NAMES[i] for i in _ADJ)

_BASE_FEATURES = (
    "elo", "glicko", "glicko_rd", "perf",
    "log_bouts", "debut", "log_minutes", "log_five_round_bouts", "log_title_bouts",
    "years_in_ufc",
    "win_rate", "ko_win_rate", "sub_win_rate", "dec_win_rate",
    "ko_loss_rate", "sub_loss_rate", "dec_loss_rate", "ko_losses", "last_was_ko_loss",
    "streak", "form", "last_result",
    "log_layoff", "long_layoff",
    "age", "age_sq", "age_over_34",
    "reach", "height",
    "southpaw", "switch",
    "moved_up", "moved_down",
    "opp_elo_mean", "beaten_elo_mean",
)
FIGHTER_FEATURES: tuple[str, ...] = (
    _BASE_FEATURES
    + tuple(f"c_{n}" for n in _RATE_NAMES)      # career, shrunk to the division
    + tuple(f"w_{n}" for n in _RATE_NAMES)      # recency-weighted, shrunk to the division
    + tuple(f"a_{n}" for n in _ADJ_NAMES)       # opponent-adjusted, shrunk to zero
)
_F = {name: i for i, name in enumerate(FIGHTER_FEATURES)}

_INTERACTIONS = ("x_age_heavy", "x_reach_heavy", "x_debut_vs_elo", "x_age_exp")
DIFF_FEATURES: tuple[str, ...] = tuple(f"d_{n}" for n in FIGHTER_FEATURES) + _INTERACTIONS
CONTEXT_FEATURES: tuple[str, ...] = (
    "s_weight_limit", "s_female", "s_five_rounds", "s_title", "s_mean_log_bouts", "s_mean_age",
    "s_debuts", "s_mean_elo",
)

_KO, _SUB, _DEC = ("KO/TKO", "DOC"), ("SUB",), ("U-DEC", "S-DEC", "M-DEC")
_NEUTRAL_LAYOFF_DAYS = 180.0


# ── configuration ────────────────────────────────────────────────────────────

# How much of a win a decision is worth to the rating systems. The values are
# FightMatrix's published tuning (a split decision is 5 of 9 scorecard points),
# adopted as-is rather than re-fitted.
DECISION_SCORES = {"S-DEC": 0.55, "M-DEC": 0.61, "U-DEC": 0.91}


@dataclass(frozen=True)
class FeatureConfig:
    # Rates are shrunk toward the division average with the weight of this many
    # typical bouts.
    prior_fights: float = 3.0
    # Half-life of the recency-weighted ("w_") rates.
    ew_half_life_days: float = 730.0
    # Per-bout decay of the recent-form score.
    form_decay: float = 0.6
    # Rating settings chosen on bouts before 2025 (docs/EXPERIMENTS.md, E-003).
    elo: EloConfig = field(default_factory=lambda: EloConfig(
        k=56.0, new_fighter_boost=1.0, new_fighter_decay=4.0,
        outcome_scores=DECISION_SCORES, inactivity_regression_per_year=0.2))
    glicko: GlickoConfig = field(default_factory=lambda: GlickoConfig(
        initial_rd=200.0, drift_per_day=4.0, outcome_scores=DECISION_SCORES))
    # The performance rating: an Elo whose "result" is mostly how the bout went
    # statistically (see performance_score) and only partly who won.
    perf: EloConfig = field(default_factory=lambda: EloConfig(
        k=80.0, new_fighter_boost=1.0, new_fighter_decay=4.0,
        inactivity_regression_per_year=0.2))
    perf_result_weight: float = 0.3


# ── state ────────────────────────────────────────────────────────────────────


class _Fighter:
    __slots__ = (
        "n", "wins", "losses", "draws", "seconds", "career", "ew", "ew_day", "adj_num",
        "adj_den", "first_day", "last_day", "last_limit", "ko_wins", "sub_wins", "dec_wins",
        "ko_losses", "sub_losses", "dec_losses", "last_was_ko_loss", "streak", "form_num",
        "form_den", "last_result", "opp_elo_sum", "beaten_elo_sum", "five_round_bouts",
        "title_bouts",
    )

    def __init__(self) -> None:
        self.n = self.wins = self.losses = self.draws = 0
        self.seconds = 0
        self.career = np.zeros(len(_STATS))
        self.ew = np.zeros(len(_STATS))
        self.ew_day: date | None = None
        self.adj_num = np.zeros(len(_ADJ))
        self.adj_den = np.zeros(len(_ADJ))
        self.first_day: date | None = None
        self.last_day: date | None = None
        self.last_limit: float | None = None
        self.ko_wins = self.sub_wins = self.dec_wins = 0
        self.ko_losses = self.sub_losses = self.dec_losses = 0
        self.last_was_ko_loss = False
        self.streak = 0
        self.form_num = self.form_den = 0.0
        self.last_result = 0.0
        self.opp_elo_sum = self.beaten_elo_sum = 0.0
        self.five_round_bouts = self.title_bouts = 0


_NEW = _Fighter()  # read-only stand-in for a fighter with no bouts yet


class FeatureBuilder:
    def __init__(self, attributes: Mapping[int, FighterAttributes],
                 config: FeatureConfig | None = None) -> None:
        self.config = config or FeatureConfig()
        self.attributes = attributes
        self.fighters: dict[int, _Fighter] = {}
        self.elo = EloSystem(self.config.elo)
        self.glicko = GlickoSystem(self.config.glicko)
        self.perf = EloSystem(self.config.perf)
        self._division_sums: dict[str, np.ndarray] = {}
        self._global_sums = np.zeros(len(_STATS))
        self._global_n = 0  # fighter-bouts with statistics

    # ── features (reads state; knows nothing about the result) ───────────────

    def features(self, matchup: Matchup) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
        """(fighter A vector, fighter B vector, antisymmetric inputs, symmetric context)."""
        division = matchup.weight_class or "?"
        limit = weight_limit(matchup.weight_class)
        vec_a = self.fighter_vector(matchup.fighter_a, matchup.day, division, limit)
        vec_b = self.fighter_vector(matchup.fighter_b, matchup.day, division, limit)
        diff = vec_a - vec_b
        diff[np.isnan(diff)] = 0.0

        heavy = 1.0 if (limit or 0) >= 205 and matchup.gender != "F" else 0.0
        d_age, d_reach = diff[_F["age"]], diff[_F["reach"]]
        debut_a, debut_b = vec_a[_F["debut"]], vec_b[_F["debut"]]
        elo_a, elo_b = vec_a[_F["elo"]], vec_b[_F["elo"]]
        mean_log_bouts = (vec_a[_F["log_bouts"]] + vec_b[_F["log_bouts"]]) / 2
        interactions = (
            d_age * heavy,
            d_reach * heavy,
            # A debutant booked against a highly rated veteran is probably good:
            # matchmaking is information about the newcomer.
            (debut_a * (elo_b - 1500) - debut_b * (elo_a - 1500)) / 100,
            d_age * mean_log_bouts,
        )
        ages = [v for v in (vec_a[_F["age"]], vec_b[_F["age"]]) if not math.isnan(v)]
        context = np.array([
            limit or 0.0,
            1.0 if matchup.gender == "F" else 0.0,
            1.0 if matchup.scheduled_rounds == 5 else 0.0,
            1.0 if matchup.is_title_fight else 0.0,
            mean_log_bouts,
            sum(ages) / len(ages) if ages else 30.0,
            debut_a + debut_b,
            (elo_a + elo_b) / 2,
        ])
        return vec_a, vec_b, np.concatenate([diff, interactions]), context

    def fighter_vector(self, fighter_id: int, on: date, division: str,
                       limit: float | None) -> np.ndarray:
        """One fighter's as-of features, in :data:`FIGHTER_FEATURES` order."""
        f = self.fighters.get(fighter_id, _NEW)
        attrs = self.attributes.get(fighter_id) or FighterAttributes()
        n = f.n
        decided = f.wins + f.losses + f.draws

        if attrs.date_of_birth:
            age = (on - attrs.date_of_birth).days / 365.25
            age_sq, age_over = (age - 30) ** 2 / 10, max(0.0, age - 34)
        else:
            age = age_sq = age_over = math.nan
        layoff = float((on - f.last_day).days) if f.last_day else _NEUTRAL_LAYOFF_DAYS
        moved = (limit - f.last_limit) if limit and f.last_limit else 0.0

        base = (
            self.elo.rating(fighter_id, on),
            self.glicko.rating(fighter_id),
            self.glicko.deviation(fighter_id, on),
            self.perf.rating(fighter_id, on),
            math.log1p(n),
            1.0 if n == 0 else 0.0,
            math.log1p(f.seconds / 60),
            math.log1p(f.five_round_bouts),
            math.log1p(f.title_bouts),
            (on - f.first_day).days / 365.25 if f.first_day else 0.0,
            (f.wins + 0.5 * f.draws + 1) / (decided + 2),
            f.ko_wins / (n + 2), f.sub_wins / (n + 2), f.dec_wins / (n + 2),
            f.ko_losses / (n + 2), f.sub_losses / (n + 2), f.dec_losses / (n + 2),
            float(min(f.ko_losses, 4)),
            1.0 if f.last_was_ko_loss else 0.0,
            float(max(-4, min(4, f.streak))),
            f.form_num / (f.form_den + 1),
            f.last_result,
            math.log(min(max(layoff, 30.0), 1500.0)),
            1.0 if layoff > 450 else 0.0,
            age, age_sq, age_over,
            attrs.reach_in if attrs.reach_in else math.nan,
            attrs.height_in if attrs.height_in else math.nan,
            1.0 if attrs.stance == "Southpaw" else 0.0,
            1.0 if attrs.stance == "Switch" else 0.0,
            1.0 if moved > 0 else 0.0,
            1.0 if moved < 0 else 0.0,
            (f.opp_elo_sum + 2 * 1500) / (n + 2),
            (f.beaten_elo_sum + 2 * 1500) / (f.wins + 2),
        )
        prior, weight = self._prior(division), self._prior_weight()
        career = self._shrunk(f.career, prior, weight)
        recent = self._shrunk(f.ew * self._decay(f.ew_day, on), prior, weight)
        adjusted = f.adj_num / (f.adj_den + weight[_ADJ]) * _SCALE[_ADJ]
        return np.concatenate([base, career * _SCALE, recent * _SCALE, adjusted])

    def profile(self, fighter_id: int, on: date) -> dict:
        """Plain as-of facts about one fighter, each rate with its sample size.

        Unlike the model inputs these are *not* shrunk: a page should show what
        actually happened and over how much evidence. A rate with nothing behind
        it is None.
        """
        f = self.fighters.get(fighter_id, _NEW)
        attrs = self.attributes.get(fighter_id) or FighterAttributes()
        c = f.career

        def rate(numerator: str, denominator: str, scale: float = 1.0, *, complement=False):
            n = float(c[_S[denominator]])
            if n <= 0:
                return {"value": None, "sample": 0.0}
            value = float(c[_S[numerator]]) / n
            return {"value": (1 - value if complement else value) * scale, "sample": round(n, 1)}

        return {
            "fighter_id": fighter_id,
            "ufc_bouts": f.n,
            "wins": f.wins, "losses": f.losses, "draws": f.draws,
            "no_contests": f.n - f.wins - f.losses - f.draws,
            "cage_minutes": round(f.seconds / 60, 1),
            "last_fight": f.last_day.isoformat() if f.last_day else None,
            "days_since_last_fight": (on - f.last_day).days if f.last_day else None,
            "age": round((on - attrs.date_of_birth).days / 365.25, 1)
            if attrs.date_of_birth else None,
            "height_in": attrs.height_in, "reach_in": attrs.reach_in, "stance": attrs.stance,
            "rating": round(self.glicko.rating(fighter_id), 1),
            "rating_rd": round(self.glicko.deviation(fighter_id, on), 1),
            "elo": round(self.elo.rating(fighter_id, on), 1),
            "performance_rating": round(self.perf.rating(fighter_id, on), 1),
            # value, and the sample it rests on (minutes or attempts)
            "sig_strikes_landed_per_min": rate("sig_l", "minutes"),
            "sig_strikes_absorbed_per_min": rate("o_sig_l", "minutes"),
            "sig_strike_accuracy": rate("sig_l", "sig_a"),
            "sig_strike_defence": rate("o_sig_l", "o_sig_a", complement=True),
            "knockdowns_per_15_min": rate("kd", "minutes", 15.0),
            "takedowns_per_15_min": rate("td_l", "minutes", 15.0),
            "takedown_accuracy": rate("td_l", "td_a"),
            "takedown_defence": rate("o_td_l", "o_td_a", complement=True),
            "submission_attempts_per_15_min": rate("sub", "minutes", 15.0),
            "control_time_share": rate("ctrl", "ctrl_min", 1 / 60),
        }

    # ── update (the only place results and statistics enter) ─────────────────

    def update(self, bout: BoutRow, stats: Mapping[int, np.ndarray] | None) -> float:
        """Fold a finished bout into the state; returns fighter A's performance score
        (NaN when the bout has no statistics)."""
        a = self.fighters.setdefault(bout.fighter_a, _Fighter())
        b = self.fighters.setdefault(bout.fighter_b, _Fighter())
        division = bout.weight_class or "?"
        elo_a = self.elo.rating(bout.fighter_a, bout.day)
        elo_b = self.elo.rating(bout.fighter_b, bout.day)
        performance = math.nan

        if stats and bout.fighter_a in stats and bout.fighter_b in stats and bout.duration_s:
            raw_a, raw_b = stats[bout.fighter_a], stats[bout.fighter_b]
            minutes = bout.duration_s / 60
            performance = performance_score(raw_a, raw_b, bout.duration_s)
            view_a, view_b = _view(raw_a, raw_b, minutes), _view(raw_b, raw_a, minutes)
            # What each fighter usually does and concedes, before this bout.
            prior, weight = self._prior(division), self._prior_weight()
            usual_a = self._shrunk(a.career, prior, weight)
            usual_b = self._shrunk(b.career, prior, weight)
            for fighter, view, opponent_usual in ((a, view_a, usual_b), (b, view_b, usual_a)):
                fighter.career += view
                fighter.ew = fighter.ew * self._decay(fighter.ew_day, bout.day) + view
                fighter.ew_day = bout.day
                expected = opponent_usual[_ADJ_MIRROR] * view[_DEN[_ADJ]]
                fighter.adj_num += view[_NUM[_ADJ]] - expected
                fighter.adj_den += view[_DEN[_ADJ]]
            both = view_a + view_b
            self._division_sums[division] = self._division_sums.get(division, 0) + both
            self._global_sums += both
            self._global_n += 2

        for fighter, opponent_elo, result in (
            (a, elo_b, _result(bout.outcome, "a")), (b, elo_a, _result(bout.outcome, "b")),
        ):
            self._update_record(fighter, bout, opponent_elo, result)

        rated = Bout(bout.fight_id, bout.day, bout.fighter_a, bout.fighter_b, bout.outcome,
                     bout.method)
        self.elo.update(rated)
        self.glicko.update(rated)
        result_a = {"a": 1.0, "b": 0.0, "draw": 0.5}.get(bout.outcome)
        if result_a is None or math.isnan(performance):
            self.perf.update(rated)
        else:
            share = self.config.perf_result_weight
            self.perf.update(rated, score_a=share * result_a + (1 - share) * performance)
        return performance

    def _update_record(self, f: _Fighter, bout: BoutRow, opponent_elo: float,
                       result: float | None) -> None:
        f.n += 1
        f.seconds += bout.duration_s or 0
        f.first_day = f.first_day or bout.day
        f.last_day = bout.day
        f.last_limit = weight_limit(bout.weight_class) or f.last_limit
        f.five_round_bouts += bout.scheduled_rounds == 5
        f.title_bouts += bout.is_title_fight
        f.opp_elo_sum += opponent_elo
        f.last_was_ko_loss = False
        if result is None:  # no contest: activity, but no evidence
            return
        f.last_result = result
        decay = self.config.form_decay
        f.form_num = decay * f.form_num + result
        f.form_den = decay * f.form_den + 1
        if result > 0:
            f.wins += 1
            f.beaten_elo_sum += opponent_elo
            f.streak = max(f.streak, 0) + 1
            f.ko_wins += bout.method in _KO
            f.sub_wins += bout.method in _SUB
            f.dec_wins += bout.method in _DEC
        elif result < 0:
            f.losses += 1
            f.streak = min(f.streak, 0) - 1
            f.ko_losses += bout.method in _KO
            f.sub_losses += bout.method in _SUB
            f.dec_losses += bout.method in _DEC
            f.last_was_ko_loss = bout.method in _KO
        else:
            f.draws += 1
            f.streak = 0

    # ── shrinkage ────────────────────────────────────────────────────────────

    def _prior_weight(self) -> np.ndarray:
        """Pseudo-count per rate: the denominator of ``prior_fights`` typical bouts."""
        typical = self._global_sums[_DEN] / max(self._global_n, 1)
        return self.config.prior_fights * typical + 1e-9

    def _prior(self, division: str) -> np.ndarray:
        """Division-average ratio per rate, itself shrunk toward the all-division ratio."""
        g_num, g_den = self._global_sums[_NUM], self._global_sums[_DEN]
        overall = np.divide(g_num, g_den, out=np.zeros(len(_RATES)), where=g_den > 0)
        sums = self._division_sums.get(division)
        if sums is None:
            return overall
        anchor = 100 * g_den / max(self._global_n, 1)  # worth 100 fighter-bouts
        return (sums[_NUM] + anchor * overall) / (sums[_DEN] + anchor + 1e-9)

    @staticmethod
    def _shrunk(sums: np.ndarray, prior: np.ndarray, weight: np.ndarray) -> np.ndarray:
        return (sums[_NUM] + weight * prior) / (sums[_DEN] + weight)

    def _decay(self, since: date | None, on: date) -> float:
        if since is None:
            return 1.0
        return 0.5 ** ((on - since).days / self.config.ew_half_life_days)


def _view(mine: np.ndarray, theirs: np.ndarray, minutes: float) -> np.ndarray:
    """One fighter's stat vector for a bout, in :data:`_STATS` order."""
    tracked = bool(mine[_R["ctrl_tracked"]] and theirs[_R["ctrl_tracked"]])
    return np.array([
        minutes,
        mine[_R["sig_l"]], mine[_R["sig_a"]], theirs[_R["sig_l"]], theirs[_R["sig_a"]],
        mine[_R["kd"]], theirs[_R["kd"]],
        mine[_R["td_l"]], mine[_R["td_a"]], theirs[_R["td_l"]], theirs[_R["td_a"]],
        mine[_R["sub"]], theirs[_R["sub"]],
        minutes if tracked else 0.0,
        mine[_R["ctrl"]] if tracked else 0.0, theirs[_R["ctrl"]] if tracked else 0.0,
        mine[_R["head_l"]], theirs[_R["head_l"]],
        mine[_R["leg_l"]], mine[_R["dist_l"]], mine[_R["ground_l"]],
    ])


# Weights of the in-fight dominance score, from a logistic regression of the
# winner on these six in-fight differentials over the 1,228 decisive bouts
# with statistics before 2010 (both orientations; research/modeling/
# fit_performance_score.py). They are frozen constants: every bout we score
# is from 2012 or later, so the weights never saw a scored bout.
_PERFORMANCE_WEIGHTS = np.array([3.4, 1.3, 1.2, 0.3, 0.6, 2.6])


def performance_differentials(mine: np.ndarray, theirs: np.ndarray, duration_s: float) -> np.ndarray:
    """How one fighter out-did the other inside a bout (antisymmetric)."""
    minutes = duration_s / 60
    sig_m, sig_t = mine[_R["sig_l"]], theirs[_R["sig_l"]]
    head_m, head_t = mine[_R["head_l"]], theirs[_R["head_l"]]
    tracked = bool(mine[_R["ctrl_tracked"]] and theirs[_R["ctrl_tracked"]])
    control = (mine[_R["ctrl"]] - theirs[_R["ctrl"]]) / duration_s if tracked else 0.0
    return np.array([
        (sig_m - sig_t) / (sig_m + sig_t + 10),                 # share of significant strikes
        mine[_R["kd"]] - theirs[_R["kd"]],                      # knockdowns
        control,                                                # share of the bout in control
        (mine[_R["td_l"]] - theirs[_R["td_l"]]) / (minutes + 5) * 5,
        mine[_R["sub"]] - theirs[_R["sub"]],                    # submission attempts
        (head_m - head_t) / (head_m + head_t + 10),             # share of head strikes
    ])


def performance_score(mine: np.ndarray, theirs: np.ndarray, duration_s: float) -> float:
    """P(a fighter with this statistical edge won the bout), in (0, 1).

    A de-noised result: a fighter who was out-struck and out-grappled but got
    the split decision scores below 0.5. Post-fight information — it feeds
    ratings and training labels, never the features of the same bout.
    """
    z = float(performance_differentials(mine, theirs, duration_s) @ _PERFORMANCE_WEIGHTS)
    z = max(-60.0, min(60.0, z))   # a corrupt stat line must not overflow exp()
    return 1 / (1 + math.exp(-z))


def _result(outcome: str, side: str) -> float | None:
    """+1 win, −1 loss, 0 draw, None for a no contest — from ``side``'s point of view."""
    if outcome == "nc":
        return None
    if outcome == "draw":
        return 0.0
    return 1.0 if outcome == side else -1.0


# ── the chronological pass ───────────────────────────────────────────────────


@dataclass
class FeatureTable:
    """Aligned per-bout arrays; row i of every array describes ``bouts[i]``."""

    bouts: list[BoutRow]
    fighter_a: np.ndarray        # (n, len(FIGHTER_FEATURES)) — may contain NaN
    fighter_b: np.ndarray
    diff: np.ndarray             # (n, len(DIFF_FEATURES)) — antisymmetric, no NaN
    context: np.ndarray          # (n, len(CONTEXT_FEATURES)) — symmetric
    # Post-fight label, like the outcome: fighter A's performance score in the
    # bout itself (NaN without statistics). Never an input to the same row.
    performance: np.ndarray = None
    diff_names: tuple[str, ...] = DIFF_FEATURES
    context_names: tuple[str, ...] = CONTEXT_FEATURES

    def __len__(self) -> int:
        return len(self.bouts)

    @property
    def days(self) -> np.ndarray:
        return np.array([b.day for b in self.bouts], dtype="datetime64[D]")

    @property
    def decisive(self) -> np.ndarray:
        return np.array([b.decisive for b in self.bouts])

    @property
    def y(self) -> np.ndarray:
        """1.0 where fighter A won (meaningful only on decisive rows)."""
        return np.array([1.0 if b.outcome == "a" else 0.0 for b in self.bouts])

    def diff_columns(self, names: Iterable[str]) -> np.ndarray:
        index = {n: i for i, n in enumerate(self.diff_names)}
        return self.diff[:, [index[n] for n in names]]

    def context_columns(self, names: Iterable[str]) -> np.ndarray:
        index = {n: i for i, n in enumerate(self.context_names)}
        return self.context[:, [index[n] for n in names]]


def _run(bouts: list[BoutRow], builder: FeatureBuilder,
         stats: Mapping[int, Mapping[int, np.ndarray]], emit: bool) -> tuple[list, list]:
    rows, performance = [], []
    previous: date | None = None
    for day, group in groupby(bouts, key=lambda b: b.day):
        if previous is not None and day < previous:
            raise ValueError(f"bouts must be chronological: {day} follows {previous}")
        previous = day
        todays = list(group)
        if emit:
            rows.extend(builder.features(Matchup.of(bout)) for bout in todays)
        for bout in todays:
            performance.append(builder.update(bout, stats.get(bout.fight_id)))
    return rows, performance


def build_feature_table(
    bouts: list[BoutRow],
    attributes: Mapping[int, FighterAttributes],
    stats: Mapping[int, Mapping[int, np.ndarray]],
    config: FeatureConfig | None = None,
) -> FeatureTable:
    """Features for every bout, each computed from strictly earlier days only."""
    rows, performance = _run(bouts, FeatureBuilder(attributes, config), stats, emit=True)
    if not rows:
        empty = np.empty((0, 0))
        return FeatureTable([], empty, empty, empty, empty, np.empty(0))
    vec_a, vec_b, diff, context = (np.vstack(column) for column in zip(*rows, strict=True))
    return FeatureTable(list(bouts), vec_a, vec_b, diff, context, np.array(performance))


def build_state(
    bouts: list[BoutRow],
    attributes: Mapping[int, FighterAttributes],
    stats: Mapping[int, Mapping[int, np.ndarray]],
    config: FeatureConfig | None = None,
) -> FeatureBuilder:
    """A builder that has absorbed ``bouts`` — ready to describe a future matchup."""
    builder = FeatureBuilder(attributes, config)
    _run(bouts, builder, stats, emit=False)
    return builder
