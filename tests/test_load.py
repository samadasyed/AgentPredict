from datetime import date

import pytest

from agentpredict import db
from agentpredict.ingest import load
from agentpredict.ingest.records import EventRecord, FighterRecord, FightRecord, RoundStats


@pytest.fixture
def conn(tmp_path):
    conn = db.connect(tmp_path / "t.sqlite")
    db.migrate(conn)
    return conn


def stats(fighter_key, rnd, sig=(10, 20), ctrl=30):
    return RoundStats(
        fighter_key=fighter_key, round=rnd, knockdowns=0, sig_landed=sig[0], sig_attempted=sig[1],
        total_landed=sig[0] + 2, total_attempted=sig[1] + 3, td_landed=1, td_attempted=2,
        sub_attempts=0, reversals=0, control_s=ctrl, head_landed=5, head_attempted=12,
        body_landed=3, body_attempted=5, leg_landed=2, leg_attempted=3, distance_landed=8,
        distance_attempted=17, clinch_landed=1, clinch_attempted=2, ground_landed=1,
        ground_attempted=1,
    )


FIGHTER_A = FighterRecord("src", "fa", "Alex Pereira", "Poatan", date(1987, 7, 7), 76.0, 79.0,
                          205.0, "Orthodox")
FIGHTER_B = FighterRecord("src", "fb", "Jiří Procházka")
EVENT = EventRecord("src", "e1", "UFC 303: Pereira vs. Prochazka 2", date(2024, 6, 29),
                    "Las Vegas, Nevada, USA")
FIGHT = FightRecord(
    source="src", key="f1", event_key="e1", fighter_a_key="fa", fighter_b_key="fb",
    card_position=1, bout_label="UFC Light Heavyweight Title Bout",
    time_format="5 Rnd (5-5-5-5-5)", outcome="a", method="KO/TKO",
    method_detail="Kick to Head At Distance", end_round=2, end_time_s=13, referee="Herb Dean",
    round_stats=(stats("fa", 1), stats("fb", 1), stats("fa", 2, sig=(4, 6), ctrl=0),
                 stats("fb", 2, sig=(1, 3), ctrl=None)),
)


def load_all(conn):
    load.upsert_fighter(conn, FIGHTER_A)
    load.upsert_fighter(conn, FIGHTER_B)
    load.upsert_event(conn, EVENT)
    return load.upsert_fight(conn, FIGHT)


def snapshot(conn):
    return {
        t: conn.execute(f"SELECT * FROM {t} ORDER BY 1, 2, 3").fetchall()
        for t in ("fighters", "events", "fights", "fight_round_stats", "fighter_xref",
                  "event_xref", "fight_xref")
    }


def test_load_derives_normalized_fight_fields(conn):
    fight_id = load_all(conn)
    row = conn.execute("SELECT * FROM fights WHERE fight_id = ?", (fight_id,)).fetchone()
    assert row["weight_class"] == "Light Heavyweight" and row["gender"] == "M"
    assert (row["is_title_fight"], row["is_interim_title"]) == (1, 0)
    assert row["scheduled_rounds"] == 5
    assert row["duration_s"] == 300 + 13
    assert (row["outcome"], row["method"], row["status"]) == ("a", "KO/TKO", "completed")
    slugs = [r[0] for r in conn.execute("SELECT slug FROM fighters ORDER BY fighter_id")]
    assert slugs == ["alex-pereira", "jiri-prochazka"]
    assert conn.execute("SELECT slug FROM events").fetchone()[0] == "ufc-303-pereira-vs-prochazka-2"


def test_fight_totals_view_sums_rounds(conn):
    fight_id = load_all(conn)
    a_id = load.resolve(conn, "fighter", "src", "fa")
    b_id = load.resolve(conn, "fighter", "src", "fb")
    a = conn.execute("SELECT * FROM fight_totals WHERE fight_id = ? AND fighter_id = ?",
                     (fight_id, a_id)).fetchone()
    assert (a["rounds_recorded"], a["sig_landed"], a["sig_attempted"], a["control_s"]) == (2, 14, 26, 30)
    b = conn.execute("SELECT control_s FROM fight_totals WHERE fight_id = ? AND fighter_id = ?",
                     (fight_id, b_id)).fetchone()
    assert b["control_s"] == 30  # NULL rounds are skipped, not treated as zero evidence of control


def test_reloading_identical_records_changes_nothing(conn):
    load_all(conn)
    conn.commit()
    before = snapshot(conn)
    load_all(conn)
    assert snapshot(conn) == before  # includes updated_at: untouched rows are not rewritten


def test_corrected_record_updates_in_place(conn):
    fight_id = load_all(conn)
    corrected = FightRecord(**{**FIGHT.__dict__, "outcome": "nc", "method": "OVERTURNED"})
    assert load.upsert_fight(conn, corrected) == fight_id
    row = conn.execute("SELECT outcome, method FROM fights").fetchone()
    assert tuple(row) == ("nc", "OVERTURNED")
    assert conn.execute("SELECT count(*) FROM fights").fetchone()[0] == 1


def test_sparse_fighter_update_keeps_known_attributes(conn):
    fighter_id = load.upsert_fighter(conn, FIGHTER_A)
    load.upsert_fighter(conn, FighterRecord("src", "fa", "Alex Pereira"))
    row = conn.execute("SELECT * FROM fighters WHERE fighter_id = ?", (fighter_id,)).fetchone()
    assert (row["reach_in"], row["stance"], row["nickname"]) == (79.0, "Orthodox", "Poatan")


def test_same_named_fighters_get_distinct_slugs(conn):
    first = load.upsert_fighter(conn, FighterRecord("src", "k1", "Bruno Silva"))
    second = load.upsert_fighter(conn, FighterRecord("src", "k2", "Bruno Silva"))
    assert first != second
    slugs = [r[0] for r in conn.execute("SELECT slug FROM fighters ORDER BY fighter_id")]
    assert slugs == ["bruno-silva", "bruno-silva-2"]


def test_second_source_can_be_linked_to_an_existing_fighter(conn):
    fighter_id = load.upsert_fighter(conn, FIGHTER_A)
    load.link_fighter(conn, "other", "9001", fighter_id)
    assert load.resolve(conn, "fighter", "other", "9001") == fighter_id
    assert load.upsert_fighter(conn, FighterRecord("other", "9001", "Alex Pereira")) == fighter_id
    assert conn.execute("SELECT count(*) FROM fighters").fetchone()[0] == 1


def test_fight_with_unknown_fighter_is_rejected(conn):
    load.upsert_fighter(conn, FIGHTER_A)
    load.upsert_event(conn, EVENT)
    with pytest.raises(load.LoadError, match="unloaded entity"):
        load.upsert_fight(conn, FIGHT)


def test_round_stats_for_a_third_fighter_are_rejected(conn):
    load.upsert_fighter(conn, FIGHTER_A)
    load.upsert_fighter(conn, FIGHTER_B)
    load.upsert_event(conn, EVENT)
    bad = FightRecord(**{**FIGHT.__dict__, "round_stats": (stats("someone-else", 1),)})
    with pytest.raises(load.LoadError, match="not one of the two fighters"):
        load.upsert_fight(conn, bad)


def test_scheduled_fight_has_no_outcome(conn):
    load.upsert_fighter(conn, FIGHTER_A)
    load.upsert_fighter(conn, FIGHTER_B)
    load.upsert_event(conn, EventRecord("src", "e2", "UFC 400", date(2027, 1, 1), status="scheduled"))
    fight_id = load.upsert_fight(conn, FightRecord(
        "src", "f2", "e2", "fa", "fb", status="scheduled", bout_label="Light Heavyweight Bout",
        time_format="3 Rnd (5-5-5)"))
    row = conn.execute("SELECT status, outcome, duration_s FROM fights WHERE fight_id = ?",
                       (fight_id,)).fetchone()
    assert tuple(row) == ("scheduled", None, None)
