from datetime import date
from pathlib import Path

from agentpredict import db
from agentpredict.cli import main
from agentpredict.ingest import ufcstats_csv

FIXTURE = Path(__file__).parent / "fixtures" / "ufcstats_csv"


def test_reads_fighters_events_and_fights():
    data = ufcstats_csv.read(FIXTURE)
    assert {e.key: (e.name, e.event_date) for e in data.events} == {
        "e2": ("Test Night: Alpha vs. Beta", date(2026, 6, 6)),
        "e1": ("Test Night: Older Card", date(2026, 5, 2)),
    }
    fights = {f.key: f for f in data.fights}
    assert set(fights) == {"f1", "f2", "f3"}
    title = fights["f3"]
    assert (title.fighter_a_key, title.fighter_b_key, title.outcome) == ("fa", "fb", "b")
    assert (title.method, title.end_round, title.end_time_s) == ("KO/TKO", 2, 298)
    assert title.card_position == 1 and fights["f2"].card_position == 2
    assert len(title.round_stats) == 4
    beta_r1 = next(s for s in title.round_stats if s.fighter_key == "fb" and s.round == 1)
    assert (beta_r1.sig_landed, beta_r1.sig_attempted, beta_r1.control_s) == (26, 51, None)


def test_only_fighters_who_fought_are_emitted_with_attributes():
    data = ufcstats_csv.read(FIXTURE)
    by_key = {f.key: f for f in data.fighters}
    assert "nf" not in by_key
    alpha = by_key["fa"]
    assert (alpha.nickname, alpha.height_in, alpha.reach_in, alpha.stance) == (
        "The First", 71.0, 72.0, "Orthodox")
    assert alpha.date_of_birth == date(1994, 7, 13)
    assert by_key["fb"].reach_in is None and by_key["fb"].date_of_birth is None


def test_shared_names_are_split_by_division_and_reported():
    data = ufcstats_csv.read(FIXTURE)
    fights = {f.key: f for f in data.fights}
    assert fights["f2"].fighter_a_key == "t2"   # middleweight bout → the 185 lb Sam Twin
    assert fights["f1"].fighter_b_key == "t1"   # flyweight bout → the 125 lb Sam Twin
    assert len(data.issues.ambiguous_names) == 2


def test_unknown_names_become_reported_placeholders():
    data = ufcstats_csv.read(FIXTURE)
    assert data.issues.placeholder_fighters == ["New Guy"]
    assert any(f.key == "name:new-guy" and f.name == "New Guy" for f in data.fighters)


def test_stale_duplicate_rows_and_orphan_events_are_handled():
    data = ufcstats_csv.read(FIXTURE)
    f2 = next(f for f in data.fights if f.key == "f2")
    assert f2.event_key == "e2"  # the row under the surviving event name wins
    assert len(data.issues.dropped_fights) == 1
    assert "Vanished Card" in data.issues.dropped_fights[0]


def test_cli_ingest_is_idempotent(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("AP_DATA_DIR", str(tmp_path))
    assert main(["ingest-csv", str(FIXTURE)]) == 0
    conn = db.connect(tmp_path / "agentpredict.sqlite", read_only=True)

    def dump():
        return [conn.execute(f"SELECT * FROM {t} ORDER BY 1, 2, 3").fetchall()
                for t in ("fighters", "events", "fights", "fight_round_stats")]

    first = dump()
    assert [len(t) for t in first] == [5, 2, 3, 6]
    assert main(["ingest-csv", str(FIXTURE)]) == 0
    assert dump() == first
    order = [r[0] for r in conn.execute(
        "SELECT x.source_key FROM fights f JOIN fight_xref x USING (fight_id) ORDER BY f.fight_id")]
    assert order == ["f1", "f2", "f3"]  # oldest fight gets the lowest id
