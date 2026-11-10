from datetime import date

import pytest

from agentpredict.ratings.elo import Bout, EloConfig, EloSystem, expected_score

D = date(2020, 1, 1)


def bout(i, a, b, outcome, day=D, method=None):
    return Bout(bout_id=i, day=day, fighter_a=a, fighter_b=b, outcome=outcome, method=method)


def test_expected_score_basics():
    assert expected_score(1500, 1500) == pytest.approx(0.5)
    assert expected_score(1900, 1500) == pytest.approx(10 / 11)
    assert expected_score(1600, 1500) + expected_score(1500, 1600) == pytest.approx(1.0)


def test_equal_fighters_exchange_half_k():
    system = EloSystem(EloConfig(k=40))
    rated = system.update(bout(1, "x", "y", "a"))
    assert (rated.pre_a, rated.pre_b, rated.expected_a) == (1500, 1500, 0.5)
    assert system.rating("x") == 1520 and system.rating("y") == 1480


def test_updates_are_zero_sum_without_newcomer_boost():
    system = EloSystem()
    system.rate([bout(1, "a", "b", "a"), bout(2, "b", "c", "draw"), bout(3, "c", "a", "b")])
    assert sum(system.ratings.values()) == pytest.approx(1500 * 3)


def test_swapping_corners_gives_the_mirrored_result():
    left, right = EloSystem(), EloSystem()
    left.rate([bout(1, "a", "b", "a"), bout(2, "a", "c", "b")])
    right.rate([bout(1, "b", "a", "b"), bout(2, "c", "a", "a")])
    assert left.ratings == pytest.approx(right.ratings)


def test_upset_moves_ratings_more_than_expected_result():
    system = EloSystem()
    system.ratings.update({"fav": 1700, "dog": 1500})
    upset = system.update(bout(1, "fav", "dog", "b"))
    assert (upset.pre_a - upset.post_a) > 20  # favourite loses more than K/2


def test_draw_pulls_ratings_together_and_no_contest_changes_nothing():
    system = EloSystem()
    system.ratings.update({"hi": 1700, "lo": 1500})
    system.update(bout(1, "hi", "lo", "draw"))
    assert system.rating("hi") < 1700 and system.rating("lo") > 1500
    before = dict(system.ratings)
    rated = system.update(bout(2, "hi", "lo", "nc"))
    assert system.ratings == before
    assert system.bout_counts == {"hi": 2, "lo": 2}
    assert (rated.bouts_a, rated.bouts_b) == (1, 1)


def test_rated_bout_reports_pre_fight_ratings_only():
    system = EloSystem()
    first, second = system.rate([bout(1, "a", "b", "a"), bout(2, "a", "b", "a")])
    assert (first.pre_a, first.pre_b) == (1500, 1500)
    assert (second.pre_a, second.pre_b) == (first.post_a, first.post_b)
    assert (second.bouts_a, second.bouts_b) == (1, 1)


def test_newcomer_boost_makes_early_bouts_count_more():
    system = EloSystem(EloConfig(k=40, new_fighter_boost=1.0, new_fighter_decay=4.0))
    system.bout_counts["vet"] = 30
    system.ratings["vet"] = 1500
    rated = system.update(bout(1, "new", "vet", "a"))
    assert rated.post_a - rated.pre_a == pytest.approx(40.0)  # K doubled for a debutant
    assert rated.pre_b - rated.post_b == pytest.approx(20.0, abs=0.05)


def test_method_multiplier_scales_the_update():
    cfg = EloConfig(k=40, method_multipliers={"KO/TKO": 1.25, "S-DEC": 0.75})
    ko, split = EloSystem(cfg), EloSystem(cfg)
    ko.update(bout(1, "a", "b", "a", method="KO/TKO"))
    split.update(bout(1, "a", "b", "a", method="S-DEC"))
    assert ko.rating("a") == 1525 and split.rating("a") == 1515


def test_inactivity_regresses_toward_the_mean_only_after_the_grace_period():
    cfg = EloConfig(inactivity_grace_days=365, inactivity_regression_per_year=0.2)
    system = EloSystem(cfg)
    system.ratings["champ"] = 1900
    system.last_fought["champ"] = date(2020, 1, 1)
    assert system.rating("champ", on=date(2020, 12, 1)) == 1900
    two_years_idle = system.rating("champ", on=date(2023, 1, 1))
    assert 1500 < two_years_idle < 1900
    assert two_years_idle == pytest.approx(1500 + 400 * 0.8 ** ((1096 - 365) / 365.25))
    assert system.rating("champ") == 1900  # stored rating is untouched


def test_rate_rejects_out_of_order_bouts_and_self_fights():
    system = EloSystem()
    with pytest.raises(ValueError):
        system.rate([bout(1, "a", "b", "a", day=date(2021, 1, 1)), bout(2, "a", "b", "a", day=D)])
    with pytest.raises(ValueError):
        system.update(bout(3, "a", "a", "a"))
    with pytest.raises(ValueError):
        system.update(bout(4, "a", "b", "win"))


def test_predict_uses_current_ratings():
    system = EloSystem()
    system.rate([bout(i, "a", "b", "a") for i in range(5)])
    assert system.predict("a", "b") > 0.6
    assert system.predict("a", "b") + system.predict("b", "a") == pytest.approx(1.0)
