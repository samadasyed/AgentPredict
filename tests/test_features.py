"""Leakage and symmetry guarantees of the feature builder."""

from dataclasses import replace
from datetime import date, timedelta

import numpy as np
import pytest

from agentpredict.modeling import features as F
from agentpredict.modeling.dataset import BoutRow
from agentpredict.modeling.features import (
    DIFF_FEATURES,
    FIGHTER_FEATURES,
    FeatureBuilder,
    FighterAttributes,
    Matchup,
    build_feature_table,
    build_state,
)


def build(league, bouts=None, attributes=None, stats=None):
    return build_feature_table(bouts if bouts is not None else league.bouts,
                               attributes if attributes is not None else league.attributes,
                               stats if stats is not None else league.stats)


def same(x, y):
    """Bit-identical, treating NaN as equal to NaN."""
    return np.array_equal(x, y, equal_nan=True)


def arrays(table, rows=slice(None)):
    return table.fighter_a[rows], table.fighter_b[rows], table.diff[rows], table.context[rows]


# ── leakage ──────────────────────────────────────────────────────────────────


def test_shapes_names_and_no_missing_model_inputs(league):
    table = build(league)
    assert table.diff.shape == (len(league.bouts), len(DIFF_FEATURES))
    assert table.fighter_a.shape == (len(league.bouts), len(FIGHTER_FEATURES))
    assert len(set(DIFF_FEATURES)) == len(DIFF_FEATURES)
    assert np.isfinite(table.diff).all() and np.isfinite(table.context).all()


@pytest.mark.parametrize("cut", [1, 37, 200, 500])
def test_features_are_bit_identical_when_all_later_bouts_are_deleted(league, cut):
    full = build(league)
    truncated = build(league, bouts=league.bouts[:cut])
    for whole, part in zip(arrays(full, slice(0, cut)), arrays(truncated), strict=True):
        assert same(whole, part)


def test_features_ignore_results_and_statistics_of_the_same_day_and_later(league):
    """Rewrite history from one day onward: features up to and including that day hold."""
    rng = np.random.default_rng(1)
    cut_day = league.bouts[300].day
    first = next(i for i, b in enumerate(league.bouts) if b.day == cut_day)
    last = max(i for i, b in enumerate(league.bouts) if b.day == cut_day)
    assert last > first, "the cut day should hold several bouts"

    bouts, stats = list(league.bouts), dict(league.stats)
    for i in range(first, len(bouts)):
        bouts[i] = replace(
            bouts[i], outcome=str(rng.choice(["a", "b", "draw", "nc"])),
            method=str(rng.choice(["KO/TKO", "SUB", "U-DEC"])),
            duration_s=int(rng.integers(10, 900)), end_round=1)
        if bouts[i].fight_id in stats:
            stats[bouts[i].fight_id] = {
                fighter: rng.permutation(totals) + 3
                for fighter, totals in stats[bouts[i].fight_id].items()}

    before, after = build(league), build(league, bouts=bouts, stats=stats)
    for x, y in zip(arrays(before, slice(0, last + 1)), arrays(after, slice(0, last + 1)),
                    strict=True):
        assert same(x, y)
    # … and the change does reach the bouts that come afterwards.
    assert not same(before.diff[last + 1:], after.diff[last + 1:])


def test_a_bout_never_sees_another_bout_from_the_same_day(league):
    """A fighter's second bout of a one-night tournament uses the pre-day state."""
    twice = next(
        (first, second)
        for i, first in enumerate(league.bouts)
        for second in league.bouts[i + 1:i + 8]
        if second.day == first.day and first.fighter_a == second.fighter_a
    )
    table = build(league)
    index = {b.fight_id: i for i, b in enumerate(league.bouts)}
    i, j = index[twice[0].fight_id], index[twice[1].fight_id]
    # Everything that does not depend on the bout's own division is unchanged.
    own = [FIGHTER_FEATURES.index(n) for n in (
        "elo", "glicko", "glicko_rd", "log_bouts", "log_minutes", "win_rate", "streak", "form",
        "log_layoff", "ko_loss_rate", "opp_elo_mean")]
    assert same(table.fighter_a[i, own], table.fighter_a[j, own])
    assert table.fighter_a[j, FIGHTER_FEATURES.index("log_layoff")] > np.log(1.5)


def test_statistics_are_requested_only_after_the_days_features_were_emitted(league, monkeypatch):
    """The builder never reads the statistics of a bout it has yet to describe."""
    log = []

    class SpyStats(dict):
        def get(self, fight_id, default=None):
            log.append(("stats", fight_id))
            return super().get(fight_id, default)

    original = FeatureBuilder.features

    def spy_features(self, matchup):
        log.append(("features", (matchup.fighter_a, matchup.fighter_b, matchup.day)))
        return original(self, matchup)

    monkeypatch.setattr(FeatureBuilder, "features", spy_features)
    build(league, stats=SpyStats(league.stats))

    position = {entry: i for i, entry in enumerate(log)}
    last_features_of_day = {}
    for bout in league.bouts:
        at = position[("features", (bout.fighter_a, bout.fighter_b, bout.day))]
        last_features_of_day[bout.day] = max(last_features_of_day.get(bout.day, -1), at)
    assert sum(kind == "stats" for kind, _ in log) == len(league.bouts)
    for bout in league.bouts:
        assert position[("stats", bout.fight_id)] > last_features_of_day[bout.day]


def test_matchup_carries_no_post_fight_information():
    assert not {"outcome", "method", "end_round", "duration_s", "fight_id"} & set(
        Matchup.__dataclass_fields__)


def test_out_of_order_bouts_are_rejected(league):
    with pytest.raises(ValueError, match="chronological"):
        build(league, bouts=[league.bouts[50], league.bouts[0]])


# ── static attributes: no information from their presence ────────────────────

_ATTRIBUTE_FEATURES = {"age", "age_sq", "age_over_34", "reach", "height", "southpaw", "switch"}
_ATTRIBUTE_INTERACTIONS = {"x_age_heavy", "x_reach_heavy", "x_age_exp"}


def test_blanking_the_fighter_profiles_changes_only_attribute_features(league):
    table, blank = build(league), build(league, attributes={})
    untouched = [i for i, n in enumerate(DIFF_FEATURES)
                 if n.removeprefix("d_") not in _ATTRIBUTE_FEATURES
                 and n not in _ATTRIBUTE_INTERACTIONS]
    assert same(table.diff[:, untouched], blank.diff[:, untouched])
    touched = [i for i in range(len(DIFF_FEATURES)) if i not in untouched]
    assert not blank.diff[:, touched].any(), "with no profiles, attribute inputs must be neutral"


def test_a_missing_attribute_gives_a_zero_difference_not_a_signal(league):
    table = build(league)
    col = DIFF_FEATURES.index("d_reach")
    missing = [i for i, b in enumerate(league.bouts)
               if league.attributes[b.fighter_a].reach_in is None
               or league.attributes[b.fighter_b].reach_in is None]
    assert missing and not table.diff[missing, col].any()
    assert not any(name.endswith("_missing") for name in DIFF_FEATURES)


# ── symmetry ─────────────────────────────────────────────────────────────────


def test_swapping_the_corners_mirrors_every_feature(league, corner_swapper):
    rng = np.random.default_rng(2)
    flip = rng.random(len(league.bouts)) < 0.5
    swapped = [corner_swapper(b) if f else b for b, f in zip(league.bouts, flip, strict=True)]
    table, mirror = build(league), build(league, bouts=swapped)

    # Equal up to floating-point rounding in the rating updates (1 − E(a, b) and
    # E(b, a) differ in the last bit); nothing systematic survives.
    def close(x, y):
        return np.allclose(x, y, rtol=1e-9, atol=1e-9, equal_nan=True)

    assert close(table.diff[~flip], mirror.diff[~flip])
    assert close(table.diff[flip], -mirror.diff[flip])
    assert close(table.context, mirror.context)
    assert close(table.fighter_a[flip], mirror.fighter_b[flip])
    assert close(table.fighter_b[flip], mirror.fighter_a[flip])


def test_describing_one_matchup_both_ways_is_exactly_antisymmetric(league):
    """Same state, fighters swapped: inputs negate bit-for-bit, context is identical."""
    builder = build_state(league.bouts[:500], league.attributes, league.stats)
    for bout in league.bouts[500:560]:
        forward = Matchup.of(bout)
        backward = replace(forward, fighter_a=forward.fighter_b, fighter_b=forward.fighter_a)
        vec_a, vec_b, diff, context = builder.features(forward)
        rev_a, rev_b, rev_diff, rev_context = builder.features(backward)
        assert same(diff, -rev_diff) and same(context, rev_context)
        assert same(vec_a, rev_b) and same(vec_b, rev_a)


def test_listing_order_is_not_a_feature(league):
    assert not [n for n in DIFF_FEATURES + F.CONTEXT_FEATURES if "corner" in n or "red" in n]


# ── content ──────────────────────────────────────────────────────────────────


def _bout(i, a, b, day, outcome="a", method="KO/TKO", duration=300, **kw):
    return BoutRow(fight_id=i, event_id=i, day=day, fighter_a=a, fighter_b=b, outcome=outcome,
                   method=method, weight_class=kw.get("weight_class", "Lightweight"), gender="M",
                   is_title_fight=False, scheduled_rounds=3, end_round=1, duration_s=duration)


def _line(sig_l, sig_a, td_l=0, td_a=0, kd=0, ctrl=0):
    return np.array([sig_l, sig_a, kd, td_l, td_a, 0, ctrl, 1, sig_l, 0, 0, sig_l, 0, 0], float)


def test_debutants_are_flagged_and_sit_exactly_at_the_division_prior():
    d = date(2020, 1, 1)
    bouts = [_bout(1, 1, 2, d), _bout(2, 3, 4, d + timedelta(days=30))]
    stats = {1: {1: _line(50, 100), 2: _line(10, 50)}}
    table = build_feature_table(bouts, {}, stats)
    names = FIGHTER_FEATURES
    assert table.fighter_a[1, names.index("debut")] == 1
    # Both newcomers get the running division average: (50 + 10) landed in 2 × 5 minutes.
    assert table.fighter_a[1, names.index("c_slpm")] == pytest.approx(6.0)
    assert table.fighter_b[1, names.index("c_slpm")] == pytest.approx(6.0)
    assert not table.diff[1].any()


def test_rates_are_shrunk_toward_the_prior_and_adjusted_for_the_opponent():
    d = date(2020, 1, 1)
    bouts = [_bout(1, 1, 2, d), _bout(2, 1, 3, d + timedelta(days=100))]
    stats = {1: {1: _line(50, 100), 2: _line(10, 50)}}
    table = build_feature_table(bouts, {}, stats, F.FeatureConfig(prior_fights=1.0))
    names = FIGHTER_FEATURES
    # Fighter 1 landed 10/min in a 5-minute bout; prior 6/min with weight of one 5-minute bout.
    assert table.fighter_a[1, names.index("c_slpm")] == pytest.approx((50 + 5 * 6.0) / (5 + 5))
    assert table.fighter_a[1, names.index("log_bouts")] == pytest.approx(np.log(2))
    assert table.fighter_a[1, names.index("win_rate")] == pytest.approx(2 / 3)
    # First bout ever: the opponent's expected concession was 0, so the whole
    # output is "above expectation", shrunk by the same one-bout weight.
    assert table.fighter_a[1, names.index("a_slpm")] == pytest.approx(50 / (5 + 5))
    # The recency-weighted rate has decayed toward the prior over the 100-day gap.
    recent = table.fighter_a[1, names.index("w_slpm")]
    assert 6.0 < recent < table.fighter_a[1, names.index("c_slpm")]


def test_layoff_age_and_weight_change_are_measured_as_of_the_bout():
    d = date(2020, 1, 1)
    attributes = {1: FighterAttributes(date_of_birth=date(1990, 1, 1))}
    bouts = [_bout(1, 1, 2, d, weight_class="Lightweight"),
             _bout(2, 1, 3, d + timedelta(days=500), weight_class="Welterweight")]
    table = build_feature_table(bouts, attributes, {})
    names = FIGHTER_FEATURES
    row = table.fighter_a[1]
    assert row[names.index("age")] == pytest.approx(31.37, abs=0.01)
    assert row[names.index("log_layoff")] == pytest.approx(np.log(500))
    assert row[names.index("long_layoff")] == 1 and row[names.index("moved_up")] == 1
    assert np.isnan(table.fighter_b[1, names.index("age")])
    assert table.diff[1, DIFF_FEATURES.index("d_age")] == 0


def test_build_state_describes_a_future_matchup_like_the_table_would(league):
    """State built from the first k bouts reproduces the table's row for bout k."""
    k = 400
    while league.bouts[k].day == league.bouts[k - 1].day:
        k += 1
    builder = build_state(league.bouts[:k], league.attributes, league.stats)
    _, _, diff, context = builder.features(Matchup.of(league.bouts[k]))
    table = build(league)
    assert same(diff, table.diff[k]) and same(context, table.context[k])


# ── the performance score: a post-fight label and a rating input ─────────────


def test_performance_score_is_antisymmetric_and_rewards_dominance():
    dominant, beaten = _line(80, 120, td_l=3, td_a=4, kd=1, ctrl=200), _line(20, 90)
    score = F.performance_score(dominant, beaten, 900)
    assert score > 0.9
    assert F.performance_score(beaten, dominant, 900) == pytest.approx(1 - score)
    assert F.performance_score(beaten, beaten, 900) == pytest.approx(0.5)
    absurd = _line(80, 120, kd=5000)                      # corrupt data must not overflow
    assert F.performance_score(absurd, beaten, 900) == 1.0
    assert 0 <= F.performance_score(beaten, absurd, 900) < 1e-20


def test_performance_rating_credits_how_the_bout_went_not_only_who_won():
    d = date(2020, 1, 1)
    bouts = [_bout(1, 1, 2, d, method="S-DEC", duration=900),
             _bout(2, 3, 4, d, method="S-DEC", duration=900),
             _bout(3, 1, 3, d + timedelta(days=90))]
    stats = {1: {1: _line(80, 120, kd=1), 2: _line(20, 90)},     # fighter 1 won and dominated
             2: {3: _line(20, 90), 4: _line(80, 120, kd=1)}}     # fighter 3 won but was dominated
    table = build_feature_table(bouts, {}, stats)
    perf, elo = FIGHTER_FEATURES.index("perf"), FIGHTER_FEATURES.index("elo")
    assert table.fighter_a[2, elo] == pytest.approx(table.fighter_b[2, elo])   # same results …
    assert table.fighter_a[2, perf] > 1500 > table.fighter_b[2, perf]          # … different bouts
    assert table.performance[0] > 0.9 and table.performance[1] < 0.1
    assert np.isnan(table.performance[2])                                      # no statistics


def test_bouts_without_statistics_still_update_records_and_ratings():
    d = date(2020, 1, 1)
    bouts = [_bout(1, 1, 2, d), _bout(2, 1, 2, d + timedelta(days=60))]
    table = build_feature_table(bouts, {}, {})
    names = FIGHTER_FEATURES
    assert table.fighter_a[1, names.index("log_bouts")] == pytest.approx(np.log(2))
    assert table.fighter_a[1, names.index("elo")] > 1500 > table.fighter_b[1, names.index("elo")]
    assert table.fighter_a[1, names.index("perf")] > 1500
    # With no statistics anywhere, every rate is the (empty) prior for both fighters.
    rates = [i for i, n in enumerate(DIFF_FEATURES) if n[:4] in ("d_c_", "d_w_", "d_a_")]
    assert not table.diff[1, rates].any() and np.isfinite(table.diff).all()
