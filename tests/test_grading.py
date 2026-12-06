import math
from datetime import UTC, datetime

import pytest

from agentpredict import db, grading, ledger

EVENT_DAY = "2026-12-12"
BEFORE = datetime(2026, 12, 11, 18, 0, tzinfo=UTC)
AFTER_LOCK = datetime(2026, 12, 12, 12, 0, 1, tzinfo=UTC)
SUNDAY = datetime(2026, 12, 13, 9, 0, tzinfo=UTC)
MODEL, MARKET = "model/logistic-v1", "market/polymarket"


@pytest.fixture
def conn(tmp_path):
    conn = db.connect(tmp_path / "t.sqlite")
    db.migrate(conn)
    names = ["Ada", "Ben", "Cal", "Dov", "Eli", "Fay", "Gus", "Hal"]
    conn.executemany("INSERT INTO fighters (fighter_id, slug, name) VALUES (?, ?, ?)",
                     [(i, n.lower(), n) for i, n in enumerate(names, start=1)])
    conn.execute("INSERT INTO events (event_id, slug, name, event_date, status) "
                 "VALUES (1, 'ufc-900', 'UFC 900', ?, 'scheduled')", (EVENT_DAY,))
    conn.executemany(
        "INSERT INTO fights (fight_id, event_id, card_position, fighter_a_id, fighter_b_id, status) "
        "VALUES (?, 1, ?, ?, ?, 'scheduled')",
        [(10, 1, 1, 2), (11, 2, 3, 4), (12, 3, 5, 6), (13, 4, 7, 8)])
    conn.commit()
    return conn


def forecast(conn, fight_id, forecaster, prob_a, when=BEFORE):
    entry = ledger.append(conn, fight_id=fight_id, forecaster=forecaster, prob_a=prob_a, issued_at=when)
    conn.commit()
    return entry


def result(conn, fight_id, outcome, method="U-DEC", status="completed"):
    conn.execute("UPDATE fights SET status = ?, outcome = ?, method = ?, end_round = 3, "
                 "end_time_s = 300 WHERE fight_id = ?", (status, outcome, method, fight_id))
    conn.commit()


def settle(conn):
    """Ada beats Ben, Dov beats Cal, a draw, and a cancelled bout."""
    result(conn, 10, "a")
    result(conn, 11, "b", method="KO/TKO")
    result(conn, 12, "draw")
    result(conn, 13, None, method=None, status="cancelled")


def test_no_ledger_forecasts_means_no_card(conn):
    settle(conn)
    assert grading.build(conn, 1) is None
    assert grading.build(conn, 999) is None


def test_each_forecast_is_scored_on_the_winner(conn):
    forecast(conn, 10, MODEL, 0.7)
    forecast(conn, 11, MODEL, 0.6)          # favoured Cal; Dov won
    settle(conn)
    card = grading.build(conn, 1)

    first, second = card["bouts"][0], card["bouts"][1]
    assert (first["a"]["name"], first["b"]["slug"], first["graded"]) == ("Ada", "ben", True)
    scored = first["forecasts"][0]
    assert (scored["prob_a"], scored["prob_winner"], scored["credit"]) == (0.7, 0.7, 1.0)
    assert scored["log_loss"] == pytest.approx(-math.log(0.7), abs=1e-6)
    assert scored["brier"] == pytest.approx(0.09)
    missed = second["forecasts"][0]
    assert (missed["prob_winner"], missed["credit"]) == (0.4, 0.0)

    [row] = card["forecasters"]
    assert (row["forecaster"], row["bouts"], row["credit"], row["accuracy"]) == (MODEL, 2, 1.0, 0.5)
    assert row["log_loss"] == pytest.approx((-math.log(0.7) - math.log(0.4)) / 2, abs=1e-6)
    assert card["lock"] == "2026-12-12T12:00:00Z"
    assert card["event"] == {"event_id": 1, "slug": "ufc-900", "name": "UFC 900", "date": EVENT_DAY}


def test_the_last_entry_before_the_lock_counts_and_later_ones_do_not(conn):
    forecast(conn, 10, MODEL, 0.55)
    kept = forecast(conn, 10, MODEL, 0.8, when=datetime(2026, 12, 12, 11, 59, 59, tzinfo=UTC))
    forecast(conn, 10, MODEL, 0.99, when=AFTER_LOCK)
    settle(conn)
    [scored] = grading.build(conn, 1)["bouts"][0]["forecasts"]
    assert (scored["prob_a"], scored["forecast_id"], scored["entry_hash"]) == (
        0.8, kept.forecast_id, kept.entry_hash)


def test_only_late_entries_means_no_card(conn):
    forecast(conn, 10, MODEL, 0.9, when=AFTER_LOCK)
    settle(conn)
    assert grading.build(conn, 1) is None


def test_draws_and_cancelled_bouts_are_listed_with_the_reason_and_scored_for_nobody(conn):
    for fight_id in (10, 12, 13):
        forecast(conn, fight_id, MODEL, 0.6)
    settle(conn)
    card = grading.build(conn, 1)
    by_id = {b["fight_id"]: b for b in card["bouts"]}
    assert (by_id[12]["graded"], by_id[12]["why_not"]) == (False, "draw")
    assert (by_id[13]["graded"], by_id[13]["why_not"]) == (False, "cancelled")
    assert "log_loss" not in by_id[12]["forecasts"][0]
    assert card["forecasters"][0]["bouts"] == 1
    assert 11 in by_id and by_id[11]["forecasts"] == []      # fought, forecast by nobody


def test_a_cancelled_bout_nobody_forecast_is_left_off(conn):
    forecast(conn, 10, MODEL, 0.6)
    settle(conn)
    assert 13 not in {b["fight_id"] for b in grading.build(conn, 1)["bouts"]}


def test_a_coin_flip_forecast_earns_half_credit(conn):
    forecast(conn, 10, MODEL, 0.5)
    settle(conn)
    assert grading.build(conn, 1)["forecasters"][0]["accuracy"] == 0.5


def test_forecasters_are_compared_only_on_bouts_both_forecast(conn):
    forecast(conn, 10, MODEL, 0.7)
    forecast(conn, 11, MODEL, 0.6)
    forecast(conn, 10, MARKET, 0.8)
    settle(conn)
    card = grading.build(conn, 1)

    assert [f["forecaster"] for f in card["forecasters"]] == [MARKET, MODEL]   # best log loss first
    [pair] = card["head_to_head"]
    assert (pair["first"], pair["second"], pair["bouts"]) == (MARKET, MODEL, 1)
    assert pair["first_log_loss"] == pytest.approx(-math.log(0.8), abs=1e-6)
    assert pair["second_log_loss"] == pytest.approx(-math.log(0.7), abs=1e-6)
    assert (pair["first_closer"], pair["second_closer"]) == (1, 0)


def test_storing_is_idempotent_and_a_changed_result_adds_a_revision(conn):
    forecast(conn, 10, MODEL, 0.7)
    settle(conn)
    first = grading.store(conn, grading.build(conn, 1), now=SUNDAY)
    assert (first.revision, first.created_at) == (1, "2026-12-13T09:00:00Z")
    assert grading.store(conn, grading.build(conn, 1), now=SUNDAY) is None

    result(conn, 10, "nc", method="OVERTURNED")               # overturned weeks later
    second = grading.store(conn, grading.build(conn, 1))
    assert second.revision == 2
    kept = grading.revisions(conn, 1)
    assert [c.revision for c in kept] == [1, 2]
    assert kept[0].body["bouts"][0]["graded"] is True          # what was published stays
    assert grading.latest(conn, 1).body["bouts"][0]["why_not"] == "no contest"
    assert [c.event_id for c in grading.index(conn)] == [1]


def test_stored_cards_cannot_be_edited_or_removed(conn):
    forecast(conn, 10, MODEL, 0.7)
    settle(conn)
    grading.store(conn, grading.build(conn, 1))
    with pytest.raises(Exception, match="append-only"):
        conn.execute("UPDATE report_cards SET body_json = '{}'")
    with pytest.raises(Exception, match="append-only"):
        conn.execute("DELETE FROM report_cards")


def test_grade_due_waits_for_results_then_stores_once(conn):
    forecast(conn, 10, MODEL, 0.7)
    night_of = datetime(2026, 12, 12, 23, 0, tzinfo=UTC)
    assert grading.grade_due(conn, now=night_of).waiting == ["UFC 900"]     # bouts still open

    settle(conn)
    report = grading.grade_due(conn, now=SUNDAY)
    assert report.cards_stored == ["UFC 900 (revision 1)"]
    again = grading.grade_due(conn, now=SUNDAY)
    assert (again.cards_stored, again.unchanged) == ([], 1)


def test_a_card_before_its_date_is_not_touched(conn):
    forecast(conn, 10, MODEL, 0.7)
    report = grading.grade_due(conn, now=BEFORE)
    assert report.as_dict() == {"cards_stored": [], "unchanged": 0, "waiting": []}


def test_a_stuck_bout_does_not_hold_the_card_back_forever(conn):
    forecast(conn, 10, MODEL, 0.7)
    forecast(conn, 11, MODEL, 0.6)
    result(conn, 10, "a")                                       # bout 11 never gets a result
    assert grading.grade_due(conn, now=SUNDAY).waiting == ["UFC 900"]
    report = grading.grade_due(conn, now=datetime(2026, 12, 14, 9, 0, tzinfo=UTC))
    assert report.cards_stored == ["UFC 900 (revision 1)"]
    stuck = grading.latest(conn, 1).body["bouts"][1]
    assert (stuck["graded"], stuck["why_not"]) == (False, "no result recorded")

    result(conn, 11, "b")                                       # it arrives later
    later = grading.grade_due(conn, now=datetime(2026, 12, 20, 9, 0, tzinfo=UTC))
    assert later.cards_stored == ["UFC 900 (revision 2)"]


def test_cli_grades_and_prints_the_report(tmp_path, monkeypatch, capsys):
    import json

    from agentpredict import cli

    monkeypatch.setenv("AP_DATA_DIR", str(tmp_path))
    assert cli.main(["grade"]) == 0
    assert json.loads(capsys.readouterr().out) == {"cards_stored": [], "unchanged": 0, "waiting": []}
