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
         (3, "bruno-silva-2", "Bruno Silva", 125), (4, "no-weight", "Bruno Silva", None)],
    )
    return conn


def test_unique_name_matches_despite_spelling_differences(conn):
    match = find_fighter(conn, "Chris Gutiérrez")
    assert (match.fighter_id, match.candidates, match.ambiguous) == (1, 1, False)


def test_unknown_name_matches_nobody(conn):
    assert find_fighter(conn, "Brand New Debutant").fighter_id is None
    assert find_fighter(conn, "   ").fighter_id is None


def test_shared_name_is_decided_by_weight_class_and_flagged(conn):
    fly = find_fighter(conn, "Bruno Silva", weight_class="Flyweight")
    mid = find_fighter(conn, "Bruno Silva", weight_class="Middleweight")
    assert (fly.fighter_id, mid.fighter_id) == (3, 2)
    assert fly.ambiguous and fly.candidates == 3


def test_shared_name_without_weight_class_is_still_deterministic(conn):
    assert find_fighter(conn, "Bruno Silva").fighter_id == 2  # lowest id; flagged ambiguous
    assert find_fighter(conn, "Bruno Silva").ambiguous
