from datetime import UTC, datetime, timedelta

import pytest

from agentpredict import db, forecasting, ledger
from agentpredict.forecasting import Proposal

NOW = datetime(2026, 12, 8, 15, 0, 0, tzinfo=UTC)


@pytest.fixture
def conn(tmp_path):
    conn = db.connect(tmp_path / "t.sqlite")
    db.migrate(conn)
    conn.execute("INSERT INTO fighters (fighter_id, slug, name) VALUES (1, 'a', 'A'), (2, 'b', 'B')")
    conn.execute(
        """INSERT INTO events (event_id, slug, name, event_date, status) VALUES
           (1, 'next', 'Next', '2026-12-12', 'scheduled'), (2, 'past', 'Past', '2026-12-05', 'completed'),
           (3, 'off', 'Off', '2026-12-19', 'cancelled')""")
    conn.execute(
        """INSERT INTO fights (fight_id, event_id, fighter_a_id, fighter_b_id, status, outcome) VALUES
           (10, 1, 1, 2, 'scheduled', NULL), (11, 1, 2, 1, 'cancelled', NULL),
           (20, 2, 1, 2, 'completed', 'a'), (30, 3, 1, 2, 'scheduled', NULL)""")
    conn.execute(
        """INSERT INTO markets (market_id, venue, venue_market_id, title, outcome0, outcome1,
                                fight_id, outcome0_is_a, first_seen_at, last_seen_at)
           VALUES (1, 'polymarket', 'c', 't', 'B', 'A', 10, 0, '2026-12-01T00:00:00Z',
                   '2026-12-08T14:00:00Z')""")
    conn.commit()
    return conn


def snapshot(conn, observed_at, bid, ask, volume=50_000):
    conn.execute("INSERT INTO market_snapshots (market_id, observed_at, best_bid, best_ask, volume) "
                 "VALUES (1, ?, ?, ?, ?)", (observed_at, bid, ask, volume))
    conn.commit()


def fixed(prob, name="model/test"):
    return lambda conn, bout, now: Proposal(name, prob, {"v": 1})


def test_only_scheduled_bouts_on_scheduled_cards_before_the_lock_are_open(conn):
    assert [b["fight_id"] for b in forecasting.open_bouts(conn, NOW)] == [10]
    just_before = datetime(2026, 12, 12, 11, 59, 59, tzinfo=UTC)
    assert len(forecasting.open_bouts(conn, just_before)) == 1
    assert forecasting.open_bouts(conn, just_before + timedelta(seconds=1)) == []


def test_issue_appends_once_and_again_only_on_a_real_move(conn):
    first = forecasting.issue(conn, [fixed(0.62)], now=NOW)
    assert [(e["fight_id"], e["prob_a"], e["previous"]) for e in first.issued] == [(10, 0.62, None)]
    again = forecasting.issue(conn, [fixed(0.625)], now=NOW + timedelta(hours=1))
    assert (again.issued, again.unchanged) == ([], 1)
    moved = forecasting.issue(conn, [fixed(0.66)], now=NOW + timedelta(hours=2))
    assert moved.issued[0]["previous"] == 0.62
    assert [e.prob_a for e in ledger.entries(conn)] == [0.62, 0.66]
    assert ledger.verify(conn) == 2


def test_nothing_is_written_after_the_lock_or_on_a_dry_run(conn):
    late = forecasting.issue(conn, [fixed(0.7)], now=datetime(2026, 12, 12, 12, 0, tzinfo=UTC))
    assert (late.bouts, late.issued) == (0, [])
    rehearsal = forecasting.issue(conn, [fixed(0.7)], now=NOW, dry_run=True)
    assert len(rehearsal.issued) == 1 and "entry_hash" not in rehearsal.issued[0]
    assert ledger.head(conn) is None


def test_each_forecaster_is_tracked_separately(conn):
    report = forecasting.issue(conn, [fixed(0.6, "model/a"), fixed(0.6, "model/b"),
                                      lambda conn, bout, now: None], now=NOW)
    assert [e["forecaster"] for e in report.issued] == ["model/a", "model/b"]
    assert report.declined == 1


def test_market_source_needs_a_firm_recent_quote_and_flips_to_fighter_a(conn):
    bout = forecasting.open_bouts(conn, NOW)[0]
    assert forecasting.market_source(conn, bout, NOW) is None                 # no snapshot yet
    snapshot(conn, "2026-12-08T08:00:00Z", 0.29, 0.31)
    assert forecasting.market_source(conn, bout, NOW) is None                 # seven hours old
    snapshot(conn, "2026-12-08T14:30:00Z", 0.20, 0.40)
    assert forecasting.market_source(conn, bout, NOW) is None                 # wide spread
    snapshot(conn, "2026-12-08T14:40:00Z", 0.29, 0.31, volume=200)
    assert forecasting.market_source(conn, bout, NOW) is None                 # barely traded
    snapshot(conn, "2026-12-08T14:50:00Z", 0.29, 0.31)
    proposal = forecasting.market_source(conn, bout, NOW)
    assert proposal.forecaster == "market/polymarket"
    assert proposal.prob_a == pytest.approx(0.70)                             # outcome 0 is fighter B
    assert proposal.detail["observed_at"] == "2026-12-08T14:50:00Z"
    snapshot(conn, "2026-12-08T15:30:00Z", 0.49, 0.51)                        # in the future: ignored
    assert forecasting.market_source(conn, bout, NOW).prob_a == pytest.approx(0.70)


def test_checkpoint_records_the_head(conn):
    assert forecasting.checkpoint(conn, "git") is None
    forecasting.issue(conn, [fixed(0.62)], now=NOW)
    head = forecasting.checkpoint(conn, "git", "abc123", now=NOW)
    assert head == ledger.head(conn)
    row = conn.execute("SELECT entry_hash, anchor, anchor_ref FROM ledger_checkpoints").fetchone()
    assert tuple(row) == (head[1], "git", "abc123")
