from datetime import date, timedelta

import pytest

from agentpredict.ratings.elo import Bout, EloConfig, EloSystem
from agentpredict.ratings.glicko import GlickoConfig, GlickoSystem

D = date(2020, 1, 1)


def bout(i, a, b, outcome, day=D, method=None):
    return Bout(bout_id=i, day=day, fighter_a=a, fighter_b=b, outcome=outcome, method=method)


def test_matches_glickmans_worked_example_for_a_single_game():
    # Glickman (1999): a 1500/RD 200 player beats a 1400/RD 30 opponent.
    # One-game update: r' = 1500 + q/(1/RD² + 1/d²) · g · (1 − E).
    system = GlickoSystem(GlickoConfig(initial_rd=350, drift_per_day=0))
    system.ratings.update({"p": 1500, "o": 1400})
    system.deviations.update({"p": 200, "o": 30})
    system.update(bout(1, "p", "o", "a"))
    assert system.rating("p") == pytest.approx(1563.6, abs=0.5)
    assert system.deviations["p"] == pytest.approx(175.2, abs=0.5)


def test_new_fighters_move_more_than_established_ones():
    system = GlickoSystem(GlickoConfig(drift_per_day=0))
    system.deviations.update({"vet": 60})
    rated = system.update(bout(1, "new", "vet", "a"))
    assert rated.post_a - rated.pre_a > 5 * (rated.pre_b - rated.post_b)
    assert rated.rd_post_a < rated.rd_pre_a and rated.rd_post_b <= rated.rd_pre_b


def test_inactivity_widens_uncertainty_up_to_the_newcomer_level_without_moving_the_rating():
    cfg = GlickoConfig(initial_rd=200, drift_per_day=3)
    system = GlickoSystem(cfg)
    system.update(bout(1, "x", "y", "a"))
    rd_now = system.deviation("x", D)
    assert system.deviation("x", D + timedelta(days=400)) > rd_now
    assert system.deviation("x", D + timedelta(days=40_000)) == cfg.initial_rd
    assert system.rating("x") == system.ratings["x"]


def test_uncertainty_flattens_the_forecast():
    sure, unsure = GlickoSystem(), GlickoSystem()
    for system, rd in ((sure, 40), (unsure, 200)):
        system.ratings.update({"hi": 1700, "lo": 1500})
        system.deviations.update({"hi": rd, "lo": rd})
    assert 0.5 < unsure.predict("hi", "lo") < sure.predict("hi", "lo")


def test_swapping_corners_gives_the_mirrored_result_and_forecast():
    left, right = GlickoSystem(), GlickoSystem()
    left.rate([bout(1, "a", "b", "a"), bout(2, "a", "c", "b")])
    right.rate([bout(1, "b", "a", "b"), bout(2, "c", "a", "a")])
    assert left.ratings == pytest.approx(right.ratings)
    assert left.deviations == pytest.approx(right.deviations)
    assert left.predict("a", "b") + left.predict("b", "a") == pytest.approx(1.0)


def test_draw_no_contest_and_fractional_wins():
    system = GlickoSystem(GlickoConfig(outcome_scores={"S-DEC": 0.6}))
    system.ratings.update({"hi": 1700, "lo": 1500})
    system.update(bout(1, "hi", "lo", "draw"))
    assert system.rating("hi") < 1700 and system.rating("lo") > 1500
    before = dict(system.ratings)
    system.update(bout(2, "hi", "lo", "nc"))
    assert system.ratings == before

    split, clear = GlickoSystem(GlickoConfig(outcome_scores={"S-DEC": 0.6})), GlickoSystem()
    split.update(bout(1, "x", "y", "a", method="S-DEC"))
    clear.update(bout(1, "x", "y", "a", method="KO/TKO"))
    assert 1500 < split.rating("x") < clear.rating("x")


def test_rejects_out_of_order_bouts():
    with pytest.raises(ValueError, match="chronological"):
        GlickoSystem().rate([bout(1, "a", "b", "a", day=D), bout(2, "a", "b", "a",
                                                                 day=D - timedelta(days=1))])


def test_elo_outcome_scores_shrink_the_update_for_close_decisions():
    close, clear = EloSystem(EloConfig(outcome_scores={"S-DEC": 0.6})), EloSystem()
    close.update(bout(1, "x", "y", "b", method="S-DEC"))
    clear.update(bout(1, "x", "y", "b", method="S-DEC"))
    assert close.rating("y") - 1500 == pytest.approx((clear.rating("y") - 1500) * 0.2)
    assert close.rating("x") + close.rating("y") == pytest.approx(3000)


def test_win_probability_matches_the_system_and_flattens_with_uncertainty():
    from agentpredict.ratings.glicko import win_probability

    system = GlickoSystem()
    system.update(Bout(1, date(2024, 1, 1), "a", "b", "a", None))
    direct = win_probability(system.rating("a"), system.deviation("a"),
                             system.rating("b"), system.deviation("b"))
    assert direct == pytest.approx(system.predict("a", "b"))
    assert win_probability(1700, 40, 1500, 40) > win_probability(1700, 200, 1500, 200) > 0.5
    assert win_probability(1500, 80, 1500, 120) == pytest.approx(0.5)
    assert win_probability(1600, 60, 1500, 90) == pytest.approx(1 - win_probability(1500, 90, 1600, 60))
