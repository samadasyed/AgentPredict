from dataclasses import replace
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


# ── several sources describing the same entities ─────────────────────────────

WIKI_A = FighterRecord("wikipedia", "Alex_Pereira", "Alex Pereira")
WIKI_B = FighterRecord("wikipedia", "Jiří_Procházka", "Jiří Procházka", stance="Southpaw")
WIKI_EVENT = EventRecord("wikipedia", "UFC_303", "UFC 303", date(2024, 6, 29), "Paradise, Nevada",
                         status="scheduled")


def schedule_from_wikipedia(conn, *, reversed_order=False):
    load.upsert_fighter(conn, WIKI_A)
    load.upsert_fighter(conn, WIKI_B)
    load.upsert_event(conn, WIKI_EVENT)
    a, b = ("Jiří_Procházka", "Alex_Pereira") if reversed_order else ("Alex_Pereira", "Jiří_Procházka")
    return load.upsert_fight(conn, FightRecord(
        "wikipedia", "UFC_303:pereira-prochazka", "UFC_303", a, b, status="scheduled",
        bout_label="Light Heavyweight Title Bout", card_position=1))


def test_stats_source_attaches_to_a_bout_scheduled_from_another_source(conn):
    scheduled_id = schedule_from_wikipedia(conn)
    assert load_all(conn) == scheduled_id                      # linked, not duplicated
    counts = [conn.execute(f"SELECT count(*) FROM {t}").fetchone()[0]
              for t in ("fighters", "events", "fights")]
    assert counts == [2, 1, 1]
    row = conn.execute("SELECT * FROM fights").fetchone()
    assert (row["status"], row["outcome"], row["method"], row["duration_s"]) == (
        "completed", "a", "KO/TKO", 313)
    assert row["referee"] == "Herb Dean" and row["time_format"] == "5 Rnd (5-5-5-5-5)"
    assert conn.execute("SELECT count(*) FROM fight_round_stats").fetchone()[0] == 4
    event = conn.execute("SELECT name, status FROM events").fetchone()
    assert tuple(event) == ("UFC 303", "completed")            # owner keeps the name; status advances


def test_reversed_listing_order_is_mirrored_onto_the_stored_order(conn):
    scheduled_id = schedule_from_wikipedia(conn, reversed_order=True)
    load_all(conn)                                             # stats source lists Pereira first
    row = conn.execute("SELECT * FROM fights WHERE fight_id = ?", (scheduled_id,)).fetchone()
    prochazka = load.resolve(conn, "fighter", "wikipedia", "Jiří_Procházka")
    assert row["fighter_a_id"] == prochazka                    # stored order is permanent
    assert row["outcome"] == "b"                               # Pereira won; he is stored as B
    stats_owner = {r[0] for r in conn.execute(
        "SELECT fighter_id FROM fight_round_stats WHERE sig_landed = 10 AND round = 1")}
    assert len(stats_owner) == 2


def test_non_owner_fills_gaps_but_conflicts_are_queued_not_applied(conn):
    load_all(conn)                                             # 'src' owns everything, Pereira won
    load.upsert_fighter(conn, FighterRecord("wikipedia", "Alex_Pereira", "Alex Pereira",
                                            stance="Southpaw", nickname="Stone Hands"))
    load.upsert_fighter(conn, WIKI_B)                          # fills Procházka's missing stance
    load.upsert_event(conn, EventRecord("wikipedia", "UFC_303", "UFC 303", date(2024, 6, 29)))
    load.upsert_fight(conn, FightRecord(
        "wikipedia", "UFC_303:pereira-prochazka", "UFC_303", "Alex_Pereira", "Jiří_Procházka",
        outcome="b", method="SUB", end_round=2, end_time_s=13))
    pereira = conn.execute("SELECT stance, nickname FROM fighters WHERE slug = 'alex-pereira'").fetchone()
    assert tuple(pereira) == ("Orthodox", "Poatan")
    assert conn.execute("SELECT stance FROM fighters WHERE slug = 'jiri-prochazka'").fetchone()[0] == "Southpaw"
    assert tuple(conn.execute("SELECT outcome, method FROM fights").fetchone()) == ("a", "KO/TKO")
    queued = {(r["entity"], r["field"], r["held_value"], r["other_value"])
              for r in conn.execute("SELECT * FROM data_discrepancies")}
    assert queued == {("fighter", "stance", "Orthodox", "Southpaw"),
                      ("fight", "outcome", "a", "b"), ("fight", "method", "KO/TKO", "SUB")}
    load.upsert_fight(conn, FightRecord(                       # re-ingest: no duplicate queue rows
        "wikipedia", "UFC_303:pereira-prochazka", "UFC_303", "Alex_Pereira", "Jiří_Procházka",
        outcome="b", method="SUB", end_round=2, end_time_s=13))
    assert conn.execute("SELECT count(*) FROM data_discrepancies").fetchone()[0] == 3


def test_result_from_a_second_source_completes_a_scheduled_bout(conn):
    load.upsert_fighter(conn, FIGHTER_A)
    load.upsert_fighter(conn, FIGHTER_B)
    load.upsert_event(conn, EventRecord("src", "e1", EVENT.name, EVENT.event_date, status="scheduled"))
    fight_id = load.upsert_fight(conn, FightRecord("src", "f1", "e1", "fa", "fb", status="scheduled",
                                                   time_format="5 Rnd (5-5-5-5-5)"))
    load.upsert_fighter(conn, WIKI_A)
    load.upsert_fighter(conn, WIKI_B)
    load.upsert_event(conn, EventRecord("wikipedia", "UFC_303", "UFC 303", date(2024, 6, 29)))
    load.upsert_fight(conn, FightRecord(
        "wikipedia", "k", "UFC_303", "Jiří_Procházka", "Alex_Pereira", outcome="b",
        method="KO/TKO", end_round=2, end_time_s=13, time_format="5 Rnd (5-5-5-5-5)"))
    row = conn.execute("SELECT * FROM fights WHERE fight_id = ?", (fight_id,)).fetchone()
    assert (row["status"], row["outcome"], row["method"], row["duration_s"]) == (
        "completed", "a", "KO/TKO", 313)


def test_same_day_events_are_told_apart_by_name(conn):
    load.upsert_event(conn, EventRecord("src", "e-nz", "UFC Fight Night: Te Huna vs. Marquardt",
                                        date(2014, 6, 28)))
    load.upsert_event(conn, EventRecord("src", "e-tx", "UFC Fight Night: Swanson vs. Stephens",
                                        date(2014, 6, 28)))
    linked = load.upsert_event(conn, EventRecord(
        "wikipedia", "w-tx", "UFC Fight Night: Swanson vs. Stephens", date(2014, 6, 28)))
    assert linked == load.resolve(conn, "event", "src", "e-tx")
    assert conn.execute("SELECT count(*) FROM events").fetchone()[0] == 2


def test_a_cancelled_bout_is_not_reused_for_a_rebooking(conn):
    scheduled_id = schedule_from_wikipedia(conn)
    conn.execute("UPDATE fights SET status = 'cancelled' WHERE fight_id = ?", (scheduled_id,))
    assert load_all(conn) != scheduled_id


def test_the_supplier_of_a_bouts_statistics_is_recorded_and_follows_a_replacement(conn):
    fight_id = load_all(conn)
    supplier = "SELECT fight_id, source FROM fight_stat_sources"
    assert [tuple(r) for r in conn.execute(supplier)] == [(fight_id, "src")]

    # A second source describing the same bout with identical statistics supplies nothing new.
    load.upsert_fighter(conn, replace(FIGHTER_A, source="mirror", key="m-fa"))
    load.upsert_fighter(conn, replace(FIGHTER_B, source="mirror", key="m-fb"))
    load.upsert_event(conn, replace(EVENT, source="mirror", key="m-e1"))
    mirrored = {**FIGHT.__dict__, "source": "mirror", "key": "m-f1", "event_key": "m-e1",
                "fighter_a_key": "m-fa", "fighter_b_key": "m-fb"}
    same = tuple(replace(s, fighter_key="m-" + s.fighter_key) for s in FIGHT.round_stats)
    assert load.upsert_fight(conn, FightRecord(**{**mirrored, "round_stats": same})) == fight_id
    assert [tuple(r) for r in conn.execute(supplier)] == [(fight_id, "src")]

    # A correction from it replaces the statistics, and the supplier with them.
    corrected = (replace(same[0], knockdowns=1), *same[1:])
    load.upsert_fight(conn, FightRecord(**{**mirrored, "round_stats": corrected}))
    assert [tuple(r) for r in conn.execute(supplier)] == [(fight_id, "mirror")]
    assert conn.execute("SELECT sum(knockdowns) FROM fight_round_stats").fetchone()[0] == 1


def test_link_event_points_a_second_source_at_an_event_without_touching_it(conn):
    load_all(conn)
    event_id = load.resolve(conn, "event", "src", "e1")
    before = tuple(conn.execute("SELECT * FROM events").fetchone())
    load.link_event(conn, "mirror", "9001", event_id)
    assert load.resolve(conn, "event", "mirror", "9001") == event_id
    assert tuple(conn.execute("SELECT * FROM events").fetchone()) == before
