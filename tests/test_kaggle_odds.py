from datetime import date

import pytest

from agentpredict import db
from agentpredict.ingest import kaggle_odds, load
from agentpredict.ingest.records import EventRecord, FighterRecord, FightRecord

HEADER = "R_fighter,B_fighter,R_odds,B_odds,date,Winner\n"


def _fight(key, a, b, outcome="a"):
    return FightRecord(
        source="src", key=key, event_key="e1", fighter_a_key=a, fighter_b_key=b,
        card_position=1, bout_label="Lightweight Bout", time_format="3 Rnd (5-5-5)",
        outcome=outcome, method="U-DEC", method_detail=None, end_round=3, end_time_s=300,
        referee=None, round_stats=(),
    )


@pytest.fixture
def conn(tmp_path):
    conn = db.connect(tmp_path / "t.sqlite")
    db.migrate(conn)
    names = {"f1": "Jiří Procházka", "f2": "Alex Pereira", "f3": "Tecia Pennington",
             "f4": "Zhang Weili", "f5": "Timothy Johnson", "f6": "Marcin Tybura",
             "f7": "Cristiane Justino", "f8": "Yana Santos"}
    with conn:
        for key, name in names.items():
            load.upsert_fighter(conn, FighterRecord("src", key, name))
        load.upsert_event(conn, EventRecord("src", "e1", "UFC Test", date(2020, 3, 7), None))
        load.upsert_fight(conn, _fight("b1", "f1", "f2"))
        load.upsert_fight(conn, _fight("b2", "f3", "f4", outcome="b"))
        load.upsert_fight(conn, _fight("b3", "f5", "f6"))
        load.upsert_fight(conn, _fight("b4", "f7", "f8"))
    return conn


def _write(tmp_path, body):
    path = tmp_path / "odds.csv"
    path.write_text(HEADER + body, encoding="utf-8")
    return path


def _rows(conn):
    return {
        r["source_name_a"]: (r["odds_a"], r["odds_b"], r["match_rule"])
        for r in conn.execute("SELECT * FROM historical_moneylines")
    }


def test_matches_exact_swapped_fuzzy_and_aliased_names(conn, tmp_path):
    path = _write(tmp_path, (
        "Alex Pereira,Jiri Prochazka,-130,110,2020-03-07,Blue\n"       # swapped order, accents
        "Tecia Torres,Weili Zhang,300,-400,2020-03-07,Blue\n"          # alias + reordered name
        "Tim Johnson,Marcin Tybura,150,-170,2020-03-08,Red\n"          # nickname, one day late
        "Cris Cyborg,Yana Kunitskaya,-900,600,2020-03-07,Red\n"        # two aliases
    ))
    report = kaggle_odds.load(conn, path)
    assert report.n_matched == 4 and not report.unmatched and not report.winner_disagrees
    rows = _rows(conn)
    # Prices follow the fighter, not the file's corner.
    assert rows["Jiri Prochazka"] == (110.0, -130.0, "exact")
    assert rows["Tecia Torres"][:2] == (300.0, -400.0)
    assert rows["Tim Johnson"] == (150.0, -170.0, "fuzzy")
    assert rows["Cris Cyborg"][:2] == (-900.0, 600.0)


def test_unpriced_unknown_and_wrong_date_rows_are_reported_not_guessed(conn, tmp_path):
    path = _write(tmp_path, (
        "Alex Pereira,Jiri Prochazka,,110,2020-03-07,Blue\n"           # a price is missing
        "Tim Johnson,Marcin Tybura,50,-170,2020-03-07,Red\n"           # not a valid moneyline
        "Somebody Else,Another Person,-110,-110,2020-03-07,Red\n"      # not our fight
        "Cris Cyborg,Yana Kunitskaya,-900,600,2020-03-12,Red\n"        # five days off
    ))
    report = kaggle_odds.load(conn, path)
    assert (report.rows, report.missing_odds, report.invalid_odds) == (4, 1, 1)
    assert report.n_matched == 0
    assert {u["red"] for u in report.unmatched} == {"Somebody Else", "Cris Cyborg"}
    assert _rows(conn) == {}


def test_winner_column_is_only_a_cross_check(conn, tmp_path):
    path = _write(tmp_path, "Jiri Prochazka,Alex Pereira,-130,110,2020-03-07,Blue\n")
    report = kaggle_odds.load(conn, path)
    assert report.n_matched == 1 and len(report.winner_disagrees) == 1
    assert conn.execute("SELECT outcome FROM fights WHERE fight_id = 1").fetchone()[0] == "a"


def test_load_is_idempotent_and_applies_corrections(conn, tmp_path):
    path = _write(tmp_path, "Jiri Prochazka,Alex Pereira,-130,110,2020-03-07,Red\n")
    kaggle_odds.load(conn, path)
    conn.execute("UPDATE historical_moneylines SET loaded_at = 'earlier'")
    conn.commit()
    kaggle_odds.load(conn, path)
    assert [tuple(r) for r in conn.execute(
        "SELECT odds_a, odds_b, loaded_at FROM historical_moneylines")] == [(-130, 110, "earlier")]

    path = _write(tmp_path, "Jiri Prochazka,Alex Pereira,-140,120,2020-03-07,Red\n")
    kaggle_odds.load(conn, path)
    row = conn.execute("SELECT odds_a, odds_b, loaded_at FROM historical_moneylines").fetchone()
    assert (row[0], row[1]) == (-140, 120) and row[2] != "earlier"


def test_market_probabilities_devig_and_drop_implausible_books(conn, tmp_path):
    path = _write(tmp_path, (
        "Jiri Prochazka,Alex Pereira,-300,240,2020-03-07,Red\n"
        "Tim Johnson,Marcin Tybura,-500,-400,2020-03-07,Red\n"         # book sums to 1.63
    ))
    kaggle_odds.load(conn, path)
    probs = kaggle_odds.market_probabilities(conn)
    assert list(probs) == [1]
    assert probs[1] == pytest.approx(0.7331, abs=5e-4)                # power method
    assert kaggle_odds.market_probabilities(conn, method="proportional")[1] == pytest.approx(
        0.7183, abs=5e-4)
