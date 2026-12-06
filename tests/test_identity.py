from datetime import date

import pytest

from agentpredict import db
from agentpredict.ingest.identity import find_fighter, name_key


@pytest.mark.parametrize(
    ("raw", "key"),
    [
        ("Chris Gutiérrez", "chris gutierrez"),
        ("Roque Conceição Jr.", "roque conceicao"),
        ("Sean O'Malley", "sean omalley"),
        ("Kai Kamaka III", "kai kamaka"),
        ("  Jiří   Procházka ", "jiri prochazka"),
        ("Rafael dos Anjos", "rafael dos anjos"),
        ("Jr", "jr"),
        ("Weili Zhang", "weili zhang"),
    ],
)
def test_name_key(raw, key):
    assert name_key(raw) == key


@pytest.fixture
def conn(tmp_path):
    conn = db.connect(tmp_path / "t.sqlite")
    db.migrate(conn)
    conn.executemany(
        "INSERT INTO fighters (fighter_id, slug, name, weight_lb) VALUES (?, ?, ?, ?)",
        [(1, "chris-gutierrez", "Chris Gutierrez", 135), (2, "bruno-silva", "Bruno Silva", 185),
         (3, "bruno-silva-2", "Bruno Silva", 125), (4, "no-weight", "Bruno Silva", None),
         (5, "junyong-park", "JunYong Park", 185), (6, "matthieu-duclos", "Matthieu Duclos", 185),
         (7, "mahammadali-osmanli", "Mahammadali Osmanli", 135),
         (8, "retired-guy", "Jon Retired", 170), (9, "marcin-kowal", "Marcin Kowal", 155),
         (10, "martin-kowal", "Martin Kowal", 155), (11, "diego-ferreira", "Diego Ferreira", 155),
         (12, "cam-nelson", "Cam Nelson", None), (13, "lance-gibson", "Lance Gibson", 170),
         (14, "lance-gibson-jr", "Lance Gibson Jr.", 155)],
    )
    conn.execute("INSERT INTO events (event_id, slug, name, event_date, status) VALUES "
                 "(1, 'recent', 'Recent', '2026-06-01', 'completed'), "
                 "(2, 'old', 'Old', '2012-06-01', 'completed')")
    recent_pairs = [(1, 2), (3, 5), (6, 7), (9, 10), (11, 12), (14, 1)]
    for a, b in recent_pairs:
        conn.execute("INSERT INTO fights (event_id, fighter_a_id, fighter_b_id, status, outcome) "
                     "VALUES (1, ?, ?, 'completed', 'a')", (a, b))
    conn.execute("INSERT INTO fights (event_id, fighter_a_id, fighter_b_id, status, outcome) "
                 "VALUES (2, 8, 4, 'completed', 'a'), (2, 13, 8, 'completed', 'a')")
    return conn


ON = date(2026, 12, 5)


def test_unique_name_matches_despite_spelling_differences(conn):
    match = find_fighter(conn, "Chris Gutiérrez")
    assert (match.fighter_id, match.method, match.candidates, match.ambiguous) == (1, "exact", 1, False)


def test_unknown_name_matches_nobody(conn):
    assert find_fighter(conn, "Brand New Debutant", on=ON).fighter_id is None
    assert find_fighter(conn, "   ").fighter_id is None
    assert find_fighter(conn, "Mononym", on=ON).fighter_id is None


def test_shared_name_is_decided_by_weight_class_and_flagged(conn):
    fly = find_fighter(conn, "Bruno Silva", weight_class="Flyweight")
    mid = find_fighter(conn, "Bruno Silva", weight_class="Middleweight")
    assert (fly.fighter_id, mid.fighter_id) == (3, 2)
    assert fly.ambiguous and fly.candidates == 3


def test_shared_name_without_weight_class_is_still_deterministic(conn):
    assert find_fighter(conn, "Bruno Silva").fighter_id == 2  # lowest id; flagged ambiguous
    assert find_fighter(conn, "Bruno Silva").ambiguous


def test_family_name_first_and_spacing_variants_match_as_reordered(conn):
    match = find_fighter(conn, "Park Jun-yong", weight_class="Middleweight", on=ON)
    assert (match.fighter_id, match.method) == (5, "reordered")


def test_extra_middle_names_match_as_subset_and_use_weight_class(conn):
    assert find_fighter(conn, "Matthieu Letho Duclos", weight_class="Middleweight", on=ON) == \
        find_fighter(conn, "Matthieu Letho Duclos", on=ON)
    duclos = find_fighter(conn, "Matthieu Letho Duclos", on=ON)
    assert (duclos.fighter_id, duclos.method) == (6, "subset")
    silva = find_fighter(conn, "Bruno Gustavo da Silva", weight_class="Flyweight", on=ON)
    assert (silva.fighter_id, silva.method) == (3, "subset")


def test_transliteration_variant_matches_as_fuzzy_only_when_unique(conn):
    osmanli = find_fighter(conn, "Mehemmedeli Osmanli", weight_class="Bantamweight", on=ON)
    assert (osmanli.fighter_id, osmanli.method) == (7, "fuzzy")
    # Two active fighters with the same surname and near-identical first names: refuse to guess.
    assert find_fighter(conn, "Marcim Kowal", weight_class="Lightweight", on=ON).fighter_id is None


def test_loose_tiers_ignore_long_retired_fighters_and_distant_divisions(conn):
    assert find_fighter(conn, "Jon P. Retired", on=ON).fighter_id is None       # last fought 2012
    assert find_fighter(conn, "Jon Retired", on=ON).fighter_id == 8             # exact still works
    assert find_fighter(conn, "Park Jun-yong", weight_class="Flyweight", on=ON).fighter_id is None


def test_different_surnames_never_fuzzy_match(conn):
    assert find_fighter(conn, "Tahir Osmanov", weight_class="Bantamweight", on=ON).fighter_id is None


def test_extra_leading_given_name_matches_as_subset(conn):
    match = find_fighter(conn, "Carlos Diego Ferreira", weight_class="Lightweight", on=ON)
    assert (match.fighter_id, match.method) == (11, "subset")


def test_short_form_of_a_first_name_matches_as_fuzzy(conn):
    match = find_fighter(conn, "Cameron Nelson", weight_class="Welterweight", on=ON)
    assert (match.fighter_id, match.method) == (12, "fuzzy")
    assert find_fighter(conn, "Ca Nelson", on=ON).fighter_id is None


def test_a_date_separates_namesakes_from_different_eras(conn):
    match = find_fighter(conn, "Lance Gibson Jr.", weight_class="Lightweight", on=ON)
    assert (match.fighter_id, match.ambiguous) == (14, False)
    assert find_fighter(conn, "Lance Gibson").ambiguous          # no date: still flagged


def test_a_source_never_matches_a_fighter_it_already_identifies(conn):
    conn.execute("INSERT INTO fighter_xref (source, source_key, fighter_id) VALUES ('s', 'k', 1)")
    assert find_fighter(conn, "Chris Gutierrez", exclude_source="s").fighter_id is None
    assert find_fighter(conn, "Chris Gutierrez", exclude_source="other").fighter_id == 1
