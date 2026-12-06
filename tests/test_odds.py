import math

import pytest

from agentpredict import odds


@pytest.mark.parametrize(
    ("american", "decimal"),
    [(-150, 1 + 100 / 150), (130, 2.30), (-100, 2.0), (100, 2.0), (-1000, 1.1), (450, 5.5)],
)
def test_american_to_decimal(american, decimal):
    assert odds.american_to_decimal(american) == pytest.approx(decimal)


@pytest.mark.parametrize("bad", [0, 50, -99, 99.9])
def test_american_rejects_impossible_prices(bad):
    with pytest.raises(ValueError):
        odds.american_to_decimal(bad)


def test_implied_probability_examples():
    assert odds.american_to_implied(-200) == pytest.approx(2 / 3)
    assert odds.american_to_implied(200) == pytest.approx(1 / 3)


@pytest.mark.parametrize("p", [0.05, 0.31, 0.5, 0.64, 0.93])
def test_fair_american_roundtrip(p):
    assert odds.american_to_implied(odds.implied_to_american(p)) == pytest.approx(p, abs=0.005)


@pytest.mark.parametrize("method", ["proportional", "power", "shin"])
@pytest.mark.parametrize("prices", [(-110, -110), (-250, 200), (-800, 550), (-1400, 800)])
def test_devig_returns_a_probability_pair(method, prices):
    p1, p2 = (odds.american_to_implied(x) for x in prices)
    a, b = odds.devig(p1, p2, method)
    assert a + b == pytest.approx(1.0, abs=1e-9)
    assert 0 < b < a < 1 or prices[0] == prices[1]


@pytest.mark.parametrize("method", ["proportional", "power", "shin"])
def test_devig_of_an_even_market_is_fifty_fifty(method):
    p = odds.american_to_implied(-110)
    a, b = odds.devig(p, p, method)
    assert a == pytest.approx(0.5) and b == pytest.approx(0.5)


def test_shin_and_power_shade_the_longshot_more_than_proportional():
    fav, dog = odds.american_to_implied(-800), odds.american_to_implied(550)
    _, dog_prop = odds.devig_proportional(fav, dog)
    _, dog_power = odds.devig_power(fav, dog)
    _, dog_shin = odds.devig_shin(fav, dog)
    assert dog_shin < dog_prop and dog_power < dog_prop


def test_shin_fair_probabilities_reproduce_the_quoted_prices():
    # Shin's model prices outcome i at  pi_i = sqrt(S * (z*p_i + (1 - z)*p_i**2)),
    # where S is the booksum and z the insider fraction. Recover z from the
    # favourite's price alone, then confirm the same z also prices the underdog.
    fav, dog = odds.american_to_implied(-300), odds.american_to_implied(240)
    total = fav + dog
    a, b = odds.devig_shin(fav, dog)
    z = (fav * fav / total - a * a) / (a - a * a)
    assert 0 < z < 0.2
    for p_fair, quoted in ((a, fav), (b, dog)):
        assert math.sqrt(total * (z * p_fair + (1 - z) * p_fair**2)) == pytest.approx(quoted, abs=1e-6)


def test_markets_without_margin_are_only_normalised():
    assert odds.devig_shin(0.6, 0.4) == pytest.approx((0.6, 0.4))
    assert odds.devig_power(0.55, 0.40) == pytest.approx((0.55 / 0.95, 0.40 / 0.95))


def test_overround():
    p = odds.american_to_implied(-110)
    assert odds.overround(p, p) == pytest.approx(0.047619, abs=1e-6)


def test_unknown_method_and_bad_inputs():
    with pytest.raises(ValueError):
        odds.devig(0.5, 0.5, "magic")
    with pytest.raises(ValueError):
        odds.devig_shin(0.0, 0.5)
