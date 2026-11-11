from datetime import date

import pytest

from agentpredict import normalize as n


@pytest.mark.parametrize("value", ["--", "---", "", "  ", None, "N/A"])
def test_missing_markers_parse_to_none(value):
    assert n.is_missing(value)
    for parser in (n.parse_of, n.parse_clock, n.parse_height_in, n.parse_reach_in,
                   n.parse_weight_lb, n.parse_date, n.parse_stance, n.normalize_method,
                   n.parse_time_format):
        assert parser(value) is None


def test_parse_of():
    assert n.parse_of("11 of 25") == (11, 25)
    assert n.parse_of(" 0 of 0 ") == (0, 0)
    with pytest.raises(ValueError):
        n.parse_of("11/25")
    with pytest.raises(ValueError):
        n.parse_of("9 of 3")


def test_parse_clock():
    assert n.parse_clock("4:58") == 298
    assert n.parse_clock("0:00") == 0
    assert n.parse_clock("12:34") == 754
    with pytest.raises(ValueError):
        n.parse_clock("4:75")


def test_physical_attributes():
    assert n.parse_height_in("5' 11\"") == 71.0
    assert n.parse_height_in("6' 4\"") == 76.0
    assert n.parse_reach_in('72"') == 72.0
    assert n.parse_reach_in("84.5\"") == 84.5
    assert n.parse_weight_lb("155 lbs.") == 155.0
    with pytest.raises(ValueError):
        n.parse_height_in("180 cm")


def test_parse_date_formats():
    assert n.parse_date("Jul 13, 1978") == date(1978, 7, 13)
    assert n.parse_date("November 21, 2026") == date(2026, 11, 21)
    assert n.parse_date("2026-11-21") == date(2026, 11, 21)
    with pytest.raises(ValueError):
        n.parse_date("21/11/2026")


def test_parse_stance():
    assert n.parse_stance("Southpaw") == "Southpaw"
    assert n.parse_stance("open stance") == "Open Stance"
    with pytest.raises(ValueError):
        n.parse_stance("Goofy")


@pytest.mark.parametrize(
    ("label", "expected"),
    [
        ("Lightweight Bout", ("Lightweight", "M", False, False, False)),
        ("Light Heavyweight Bout", ("Light Heavyweight", "M", False, False, False)),
        ("Super Heavyweight Bout", ("Super Heavyweight", "M", False, False, False)),
        ("Women's Strawweight Bout", ("Women's Strawweight", "F", False, False, False)),
        ("UFC Light Heavyweight Title Bout", ("Light Heavyweight", "M", True, False, False)),
        ("UFC Interim Heavyweight Title Bout", ("Heavyweight", "M", True, True, False)),
        ("UFC Women's Bantamweight Title Bout", ("Women's Bantamweight", "F", True, False, False)),
        ("UFC Superfight Championship Bout", (None, "M", True, False, False)),
        ("Catch Weight Bout", ("Catch Weight", "M", False, False, False)),
        ("Open Weight Bout", ("Open Weight", "M", False, False, False)),
        ("UFC 5 Tournament Title Bout", (None, "M", False, False, True)),
        ("Ultimate Fighter 3 Middleweight Tournament Title Bout",
         ("Middleweight", "M", False, False, True)),
    ],
)
def test_parse_bout_label(label, expected):
    parsed = n.parse_bout_label(label)
    assert (parsed.weight_class, parsed.gender, parsed.is_title_fight,
            parsed.is_interim_title, parsed.is_tournament) == expected


@pytest.mark.parametrize(
    ("raw", "code"),
    [
        ("KO/TKO ", "KO/TKO"), ("Submission", "SUB"), ("Decision - Unanimous ", "U-DEC"),
        ("Decision - Split", "S-DEC"), ("Decision - Majority", "M-DEC"),
        ("TKO - Doctor's Stoppage", "DOC"), ("DQ", "DQ"), ("Overturned", "OVERTURNED"),
        ("Could Not Continue", "CNC"), ("Other", "OTHER"),
    ],
)
def test_normalize_method(raw, code):
    assert n.normalize_method(raw) == code


def test_unknown_method_fails_loudly():
    with pytest.raises(ValueError):
        n.normalize_method("Technical Decision")


def test_parse_time_format():
    assert n.parse_time_format("3 Rnd (5-5-5)") == n.TimeFormat(3, (300, 300, 300))
    assert n.parse_time_format("5 Rnd (5-5-5-5-5)").scheduled_rounds == 5
    assert n.parse_time_format("1 Rnd + OT (12-3)") == n.TimeFormat(2, (720, 180))
    assert n.parse_time_format("1 Rnd + 2OT (15-3-3)") == n.TimeFormat(3, (900, 180, 180))
    assert n.parse_time_format("3 Rnd + OT (5-5-5-5)") == n.TimeFormat(4, (300, 300, 300, 300))
    assert n.parse_time_format("1 Rnd (20)") == n.TimeFormat(1, (1200,))
    assert n.parse_time_format("No Time Limit") == n.TimeFormat(None, ())
    with pytest.raises(ValueError):
        n.parse_time_format("Three rounds")


def test_fight_duration():
    three = n.parse_time_format("3 Rnd (5-5-5)")
    assert n.fight_duration_s(1, 30, three) == 30
    assert n.fight_duration_s(2, 298, three) == 598
    assert n.fight_duration_s(3, 300, three) == 900
    assert n.fight_duration_s(2, 60, n.parse_time_format("1 Rnd + OT (12-3)")) == 780
    assert n.fight_duration_s(1, 1234, n.parse_time_format("No Time Limit")) == 1234
    with pytest.raises(ValueError):
        n.fight_duration_s(4, 10, three)
    with pytest.raises(ValueError):
        n.fight_duration_s(1, 301, three)


def test_slugify():
    assert n.slugify("José Aldo Jr.") == "jose-aldo-jr"
    assert n.slugify("Dricus Du Plessis") == "dricus-du-plessis"
    assert n.slugify("Sean O'Malley") == "sean-omalley"
    assert n.slugify("UFC 300: Pereira vs. Hill") == "ufc-300-pereira-vs-hill"
    with pytest.raises(ValueError):
        n.slugify("!!!")
