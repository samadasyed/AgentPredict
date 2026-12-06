import sqlite3
from datetime import UTC, datetime, timedelta

import pytest

from agentpredict import db, ledger

T0 = datetime(2026, 12, 6, 12, 0, 0, tzinfo=UTC)


@pytest.fixture
def conn(tmp_path):
    conn = db.connect(tmp_path / "t.sqlite")
    db.migrate(conn)
    conn.execute("INSERT INTO fighters (fighter_id, slug, name) VALUES (1, 'a', 'A'), (2, 'b', 'B')")
    conn.execute(
        "INSERT INTO events (event_id, slug, name, event_date, status) "
        "VALUES (1, 'e', 'E', '2026-12-12', 'scheduled')"
    )
    conn.execute(
        "INSERT INTO fights (fight_id, event_id, fighter_a_id, fighter_b_id, status) "
        "VALUES (10, 1, 1, 2, 'scheduled'), (11, 1, 2, 1, 'scheduled')"
    )
    conn.commit()
    return conn


def add(conn, i=0, **kw):
    args = {"fight_id": 10, "forecaster": "model/elo-v1", "prob_a": 0.61,
            "issued_at": T0 + timedelta(minutes=i)}
    args.update(kw)
    return ledger.append(conn, **args)


def test_chain_links_from_genesis(conn):
    first = add(conn, 0)
    second = add(conn, 1, forecaster="market/polymarket", prob_a=0.58)
    assert first.prev_hash == ledger.GENESIS_HASH
    assert second.prev_hash == first.entry_hash
    assert ledger.head(conn) == (second.forecast_id, second.entry_hash)
    assert ledger.verify(conn) == 2


def test_hash_is_deterministic_and_content_sensitive():
    base = ("0" * 64, 10, "model/elo-v1", "2026-12-06T12:00:00Z", 0.61, "{}")
    assert ledger.compute_hash(*base) == ledger.compute_hash(*base)
    for i, changed in enumerate(["1" * 64, 11, "model/elo-v2", "2026-12-06T12:00:01Z", 0.62, '{"k":1}']):
        mutated = list(base)
        mutated[i] = changed
        assert ledger.compute_hash(*mutated) != ledger.compute_hash(*base)


def test_detail_key_order_does_not_change_the_hash(conn):
    a = add(conn, 0, detail={"version": "1", "volume": 2000})
    b_hash = ledger.compute_hash(a.prev_hash, a.fight_id, a.forecaster, a.issued_at, a.prob_a,
                                 ledger.canonical_json({"volume": 2000, "version": "1"}))
    assert a.entry_hash == b_hash


def test_updates_and_deletes_are_rejected_by_the_database(conn):
    add(conn)
    with pytest.raises(sqlite3.IntegrityError, match="append-only"):
        conn.execute("UPDATE forecasts SET prob_a = 0.99")
    with pytest.raises(sqlite3.IntegrityError, match="append-only"):
        conn.execute("DELETE FROM forecasts")


def test_verify_detects_tampering_even_if_triggers_are_bypassed(conn):
    add(conn, 0)
    add(conn, 1)
    add(conn, 2)
    conn.execute("DROP TRIGGER forecasts_no_update")
    conn.execute("UPDATE forecasts SET prob_a = 0.9 WHERE forecast_id = 2")
    with pytest.raises(ledger.LedgerError, match="forecast 2"):
        ledger.verify(conn)


def test_verify_detects_a_removed_entry(conn):
    add(conn, 0)
    add(conn, 1)
    add(conn, 2)
    conn.execute("DROP TRIGGER forecasts_no_delete")
    conn.execute("DELETE FROM forecasts WHERE forecast_id = 2")
    with pytest.raises(ledger.LedgerError, match="broken link"):
        ledger.verify(conn)


def test_previously_published_head_must_remain_in_the_chain(conn):
    published = add(conn, 0).entry_hash
    add(conn, 1)
    assert ledger.verify(conn, expect_contains=published) == 2
    with pytest.raises(ledger.LedgerError, match="not in the ledger"):
        ledger.verify(conn, expect_contains="f" * 64)


def test_entries_cannot_be_backdated_behind_the_head(conn):
    add(conn, 5)
    with pytest.raises(ledger.LedgerError, match="time order"):
        add(conn, 0)
    assert ledger.verify(conn) == 1


@pytest.mark.parametrize("bad", [0.0, 1.0, -0.1, 1.5])
def test_degenerate_probabilities_are_rejected(conn, bad):
    with pytest.raises(ledger.LedgerError):
        add(conn, prob_a=bad)


def test_reissue_is_a_new_entry_not_an_overwrite(conn):
    add(conn, 0, prob_a=0.61)
    add(conn, 30, prob_a=0.55)
    rows = conn.execute(
        "SELECT prob_a FROM forecasts WHERE fight_id = 10 ORDER BY issued_at"
    ).fetchall()
    assert [r[0] for r in rows] == [0.61, 0.55]


def test_empty_ledger(conn):
    assert ledger.head(conn) is None
    assert ledger.verify(conn) == 0
