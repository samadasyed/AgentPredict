import json
import sqlite3
from datetime import UTC, datetime, timedelta

import pytest

from agentpredict import backup, db, forecasting, ledger

T0 = datetime(2026, 12, 6, 12, 0, 0, tzinfo=UTC)


@pytest.fixture
def conn(tmp_path):
    conn = db.connect(tmp_path / "live.sqlite")
    db.migrate(conn)
    conn.execute("INSERT INTO fighters (fighter_id, slug, name) VALUES (1, 'a', 'A'), (2, 'b', 'B')")
    conn.execute(
        "INSERT INTO events (event_id, slug, name, event_date, status) "
        "VALUES (1, 'e', 'E', '2026-12-12', 'scheduled')"
    )
    conn.execute(
        "INSERT INTO fights (fight_id, event_id, fighter_a_id, fighter_b_id, status) "
        "VALUES (10, 1, 1, 2, 'scheduled')"
    )
    conn.commit()
    return conn


def issue(conn, minutes, prob_a=0.6):
    entry = ledger.append(conn, fight_id=10, forecaster="model/x", prob_a=prob_a,
                          issued_at=T0 + timedelta(minutes=minutes))
    conn.commit()
    return entry


def test_snapshot_copies_the_ledger_and_is_readable_on_its_own(conn, tmp_path):
    issue(conn, 0)
    second = issue(conn, 1, 0.7)

    path = backup.snapshot(tmp_path / "live.sqlite", tmp_path / "backups", now=T0)

    assert path.name == "agentpredict-20261206T120000Z.sqlite"
    copy = db.connect(path, read_only=True)
    assert ledger.verify(copy) == 2
    assert ledger.head(copy) == (second.forecast_id, second.entry_hash)
    assert not list((tmp_path / "backups").glob("*.partial"))


def test_snapshot_refuses_a_ledger_that_does_not_verify(conn, tmp_path):
    issue(conn, 0)
    conn.execute("DROP TRIGGER forecasts_no_update")
    conn.execute("UPDATE forecasts SET prob_a = 0.9")
    conn.commit()

    with pytest.raises(ledger.LedgerError):
        backup.snapshot(tmp_path / "live.sqlite", tmp_path / "backups", now=T0)

    assert list((tmp_path / "backups").iterdir()) == []


def test_snapshot_works_while_another_connection_holds_a_write(conn, tmp_path):
    issue(conn, 0)
    conn.execute("BEGIN IMMEDIATE")
    conn.execute("UPDATE fighters SET name = 'changed' WHERE fighter_id = 1")
    try:
        path = backup.snapshot(tmp_path / "live.sqlite", tmp_path / "backups", now=T0)
    finally:
        conn.execute("ROLLBACK")

    copy = sqlite3.connect(path)
    assert copy.execute("SELECT name FROM fighters WHERE fighter_id = 1").fetchone()[0] == "A"


def test_prune_keeps_the_newest_snapshots(conn, tmp_path):
    made = [backup.snapshot(tmp_path / "live.sqlite", tmp_path / "backups",
                            now=T0 + timedelta(days=day)) for day in range(4)]

    removed = backup.prune(tmp_path / "backups", keep=2)

    assert removed == made[:2]
    assert sorted((tmp_path / "backups").iterdir()) == made[2:]
    with pytest.raises(ValueError):
        backup.prune(tmp_path / "backups", keep=0)


def test_checkpoints_match_the_ledger_they_were_published_from(conn, tmp_path):
    file = tmp_path / "checkpoints.jsonl"
    assert backup.verify_checkpoints(conn, file) == 0      # nothing published yet

    issue(conn, 0)
    forecasting.publish_checkpoint(conn, file, now=T0 + timedelta(minutes=1))
    issue(conn, 2, 0.7)
    forecasting.publish_checkpoint(conn, file, now=T0 + timedelta(minutes=3))

    assert backup.verify_checkpoints(conn, file) == 2


def test_a_rewritten_ledger_fails_against_published_checkpoints(conn, tmp_path):
    file = tmp_path / "checkpoints.jsonl"
    issue(conn, 0)
    forecasting.publish_checkpoint(conn, file, now=T0 + timedelta(minutes=1))

    # Rebuild a self-consistent chain with a different first forecast.
    conn.execute("DROP TRIGGER forecasts_no_delete")
    conn.execute("DELETE FROM ledger_checkpoints")
    conn.execute("DELETE FROM forecasts")
    conn.commit()
    issue(conn, 0, 0.4)
    assert ledger.verify(conn) == 1

    with pytest.raises(ledger.LedgerError, match="not in the ledger"):
        backup.verify_checkpoints(conn, file)


def test_a_checkpoint_at_the_wrong_position_fails(conn, tmp_path):
    file = tmp_path / "checkpoints.jsonl"
    entry = issue(conn, 0)
    file.write_text(json.dumps({"created_at": "2026-12-06T12:01:00Z", "entries": 7,
                                "entry_hash": entry.entry_hash}) + "\n")

    with pytest.raises(ledger.LedgerError, match="now at entry 1"):
        backup.verify_checkpoints(conn, file)


def test_cli_verifies_then_backs_up(tmp_path, monkeypatch, capsys):
    from agentpredict import cli

    monkeypatch.setenv("AP_DATA_DIR", str(tmp_path))
    live = db.connect(tmp_path / "agentpredict.sqlite")
    db.migrate(live)
    live.execute("INSERT INTO fighters (fighter_id, slug, name) VALUES (1, 'a', 'A'), (2, 'b', 'B')")
    live.execute("INSERT INTO events (event_id, slug, name, event_date, status) "
                 "VALUES (1, 'e', 'E', '2026-12-12', 'scheduled')")
    live.execute("INSERT INTO fights (fight_id, event_id, fighter_a_id, fighter_b_id, status) "
                 "VALUES (10, 1, 1, 2, 'scheduled')")
    live.commit()
    issue(live, 0)
    file = tmp_path / "checkpoints.jsonl"
    forecasting.publish_checkpoint(live, file, now=T0 + timedelta(minutes=1))

    assert cli.main(["verify-ledger", "--checkpoints", str(file)]) == 0
    assert json.loads(capsys.readouterr().out)["checkpoints_matched"] == 1
    assert cli.main(["backup", "--keep", "3"]) == 0
    assert len(list((tmp_path / "backups").glob("agentpredict-*.sqlite"))) == 1

    file.write_text(json.dumps({"created_at": "x", "entries": 1, "entry_hash": "f" * 64}) + "\n")
    assert cli.main(["verify-ledger", "--checkpoints", str(file)]) == 1
    assert "LEDGER CHECK FAILED" in capsys.readouterr().err
