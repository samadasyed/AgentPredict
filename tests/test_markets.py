import json
from dataclasses import replace
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

import httpx
import pytest

from agentpredict import db
from agentpredict.fetch import Fetcher
from agentpredict.ingest import load
from agentpredict.ingest.records import EventRecord, FighterRecord, FightRecord
from agentpredict.markets import archive, polymarket, quality
from agentpredict.rawstore import RawStore

FIXTURE = Path(__file__).parent / "fixtures" / "polymarket" / "events_open.json"
SEEN = datetime(2026, 12, 6, 5, 20, tzinfo=UTC)


@pytest.fixture
def payload():
    return json.loads(FIXTURE.read_text(encoding="utf-8"))


@pytest.fixture
def markets(payload):
    return {m.outcomes: m for m in polymarket.parse_events(payload)}


@pytest.fixture
def conn(tmp_path):
    conn = db.connect(tmp_path / "t.sqlite")
    db.migrate(conn)
    load.upsert_event(conn, EventRecord("src", "e", "UFC 335", date(2026, 12, 12),
                                        status="scheduled"))
    bouts = [("Charles Oliveira", "Diego Lopes"), ("Alex Pereira", "Sergei Pavlovich"),
             ("Damian Pinas", "Christopher Ewert"), ("Roque Conceição Jr.", "Nilson Rojas")]
    for i, (a, b) in enumerate(bouts):
        load.upsert_fighter(conn, FighterRecord("src", a, a))
        load.upsert_fighter(conn, FighterRecord("src", b, b))
        load.upsert_fight(conn, FightRecord("src", f"f{i}", "e", a, b, status="scheduled"))
    return conn


# ── parsing ──────────────────────────────────────────────────────────────────


def test_only_two_way_moneylines_are_kept(payload, markets):
    listed = sum(len(e["markets"]) for e in payload["data"])
    assert listed == 22 and len(markets) == 10                # props and futures dropped
    main = markets[("Charles Oliveira", "Diego Lopes")]
    assert main.title.startswith("UFC 335: Charles Oliveira vs. Diego Lopes")
    assert (main.best_bid, main.best_ask, main.last_trade) == (0.57, 0.59, 0.61)
    assert main.volume == pytest.approx(4000.016242) and main.liquidity > 6000
    assert main.starts_at == datetime(2026, 12, 12, 21, tzinfo=UTC)
    assert main.weight_class == "Lightweight" and main.event_slug == "ufc-cha1-die4-2026-12-12"
    assert not main.closed and main.resolution is None and all(main.tokens)
    assert markets[("Jacqueline Cavalcanti", "Michelle Montague")].weight_class == \
        "Women's Bantamweight"


def test_closed_markets_report_how_they_resolved():
    def event(prices):
        return {"slug": "s", "title": "T", "markets": [{
            "conditionId": "0x1", "sportsMarketType": "moneyline", "outcomes": '["A B", "C D"]',
            "outcomePrices": json.dumps(prices), "closed": True,
            "closedTime": "2026-05-17 05:45:35+00", "clobTokenIds": '["1", "2"]'}]}

    won, lost, void = (polymarket.parse_events(event(p))[0]
                       for p in (["1", "0"], ["0", "1"], ["0.5", "0.5"]))
    assert (won.resolution, lost.resolution, void.resolution) == ("outcome0", "outcome1", "split")
    assert won.closed_at == datetime(2026, 5, 17, 5, 45, 35, tzinfo=UTC)


def test_listing_urls():
    assert polymarket.open_events_url() == (
        "https://gamma-api.polymarket.com/events/pagination?tag_slug=ufc&closed=false&limit=100")
    assert polymarket.open_events_url(100).endswith("&offset=100")


# ── price quality ────────────────────────────────────────────────────────────


@pytest.mark.parametrize(
    ("bid", "ask", "volume", "firm", "reason", "mid"),
    [
        (0.57, 0.59, 4000.0, True, None, 0.58),
        (0.65, 0.67, 76.0, False, "thin", 0.66),       # tight quotes, almost nothing traded
        (0.04, 0.38, 50000.0, False, "wide", 0.21),
        (0.60, 0.64, 1000.0, True, None, 0.62),        # exactly at both limits
        (None, 0.38, 5000.0, False, "one-sided", None),
        (0.0, 1.0, 5000.0, False, "one-sided", None),
    ],
)
def test_quote_assessment(bid, ask, volume, firm, reason, mid):
    quote = quality.assess(bid, ask, volume)
    assert (quote.firm, quote.reason, quote.mid) == (firm, reason, mid)


# ── matching and storing ─────────────────────────────────────────────────────


def test_market_is_matched_in_either_listing_order(conn, markets):
    same = archive.match_bout(conn, markets[("Charles Oliveira", "Diego Lopes")])
    flipped = archive.match_bout(conn, markets[("Sergei Pavlovich", "Alex Pereira")])
    assert (same[1], same[2]) == (True, "exact")
    assert (flipped[1], flipped[2]) == (False, "exact")
    assert same[0] != flipped[0]


def test_venue_spellings_still_match_and_say_how(conn, markets):
    short = archive.match_bout(conn, markets[("Chris Ewert", "Damian Pinas")])
    assert (short[1], short[2]) == (False, "fuzzy")                      # Chris / Christopher
    suffix = archive.match_bout(conn, markets[("Roque Conceição", "Nilson Rojas")])
    assert (suffix[1], suffix[2]) == (True, "exact")                     # 'Jr.' ignored


def test_no_match_without_a_bout_a_date_or_on_another_weekend(conn, markets):
    assert archive.match_bout(conn, markets[("Kyler Phillips", "Ethyn Ewing")]) is None
    main = markets[("Charles Oliveira", "Diego Lopes")]
    assert archive.match_bout(conn, replace(main, starts_at=None)) is None
    assert archive.match_bout(conn, replace(main, starts_at=main.starts_at + timedelta(days=7))) \
        is None
    # Dates a day apart (non-US cards) still match.
    assert archive.match_bout(conn, replace(main, starts_at=main.starts_at + timedelta(hours=20)))


def test_surnames_alone_match_only_when_unambiguous(conn, markets):
    main = markets[("Charles Oliveira", "Diego Lopes")]
    by_surname = replace(main, outcomes=("Oliveira", "Lopes"))
    assert archive.match_bout(conn, by_surname)[2] == "surname"
    load.upsert_fighter(conn, FighterRecord("src", "x", "Vinicius Oliveira"))
    load.upsert_fighter(conn, FighterRecord("src", "y", "Bruno Lopes"))
    load.upsert_fight(conn, FightRecord("src", "f9", "e", "x", "y", status="scheduled"))
    assert archive.match_bout(conn, by_surname) is None


def test_recording_appends_snapshots_and_matches_later(conn, markets):
    report = archive.ArchiveReport()
    unlisted = markets[("Kyler Phillips", "Ethyn Ewing")]
    with conn:
        for market in markets.values():
            archive.record(conn, market, SEEN, doc_id=None, report=report)
        archive.record(conn, unlisted, SEEN, doc_id=None, report=report)      # same instant
    assert (report.new_markets, report.snapshots) == (10, 10)
    assert len(report.newly_matched) == 4 and unlisted.title in report.unmatched

    # The bout is ingested afterwards; the next look matches it and adds a snapshot.
    for name in unlisted.outcomes:
        load.upsert_fighter(conn, FighterRecord("src", name, name))
    load.upsert_fight(conn, FightRecord("src", "late", "e", *reversed(unlisted.outcomes),
                                        status="scheduled"))
    later = archive.ArchiveReport()
    moved = replace(unlisted, best_bid=0.30, best_ask=0.32, volume=2500.0)
    with conn:
        archive.record(conn, moved, SEEN + timedelta(hours=1), doc_id=None, report=later)
    assert (later.new_markets, later.snapshots, len(later.newly_matched)) == (0, 1, 1)
    fight_id = load.resolve(conn, "fight", "src", "late")
    view = archive.market_view(conn, fight_id)
    assert (view.prob_a, view.firm, view.spread) == (0.69, True, 0.02)        # 1 - 0.31: flipped
    assert view.observed_at == "2026-12-06T06:20:00Z"
    earlier = archive.market_view(conn, fight_id, as_of="2026-12-06T05:30:00Z")
    assert (earlier.firm, earlier.reason) == (False, "wide")


def test_market_view_is_none_without_a_market(conn):
    assert archive.market_view(conn, 1) is None


# ── the whole pass ───────────────────────────────────────────────────────────


def test_pass_archives_open_markets_then_records_resolutions(tmp_path, conn, payload):
    clock = {"now": SEEN}
    state = {"listing": payload}
    closed_event = {"slug": "ufc-cha1-die4-2026-12-12", "title": "x", "markets": [{
        **payload["data"][0]["markets"][0], "closed": True, "outcomePrices": '["0", "1"]',
        "closedTime": "2026-12-13 05:10:00+00"}]}
    requested = []

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/robots.txt":
            return httpx.Response(404)
        requested.append(request.url.path)
        if request.url.path == "/events/pagination":
            return httpx.Response(200, json=state["listing"])
        if request.url.path.endswith("ufc-cha1-die4-2026-12-12"):
            return httpx.Response(200, json=closed_event)
        return httpx.Response(404)

    fetcher = Fetcher(conn, RawStore(tmp_path / "raw"), user_agent="TestBot/1.0",
                      client=httpx.Client(transport=httpx.MockTransport(handler)),
                      sleep=lambda s: None, now=lambda: clock["now"])
    first = archive.sync_polymarket(conn, fetcher, max_age=timedelta(0))
    assert (first.markets_listed, first.new_markets, first.snapshots, first.resolved) == (
        10, 10, 10, 0)
    assert len(first.unmatched) == 6 and requested == ["/events/pagination"]

    # A week later the card is over: nothing is listed any more.
    clock["now"] = SEEN + timedelta(days=7)
    state["listing"] = {"data": [], "pagination": {"hasMore": False}}
    second = archive.sync_polymarket(conn, fetcher, max_age=timedelta(0))
    assert second.markets_listed == 0 and second.resolved == 1
    assert len(second.warnings) == 9                                       # the 404s, reported
    row = conn.execute(
        "SELECT resolution, closed_at, outcome0_is_a FROM markets WHERE outcome0 = ?",
        ("Charles Oliveira",)).fetchone()
    assert tuple(row) == ("outcome1", "2026-12-13T05:10:00Z", 1)
    assert conn.execute("SELECT count(*) FROM market_snapshots").fetchone()[0] == 10
