import json
from datetime import UTC, datetime, timedelta
from urllib.parse import parse_qs, urlparse

import httpx
import pytest

from agentpredict import cli
from agentpredict.fetch import Fetcher
from agentpredict.markets import archive, history, polymarket
from agentpredict.rawstore import RawStore
from test_markets import SEEN, conn, markets, payload  # noqa: F401  (fixtures)

NOW = datetime(2026, 12, 6, 18, 0, 30, tzinfo=UTC)
END = int(NOW.timestamp()) // 60 * 60


def test_price_history_url_and_parser():
    url = polymarket.price_history_url("123", 1000, 2000)
    assert url == "https://clob.polymarket.com/prices-history?market=123&startTs=1000&endTs=2000&fidelity=10"
    text = json.dumps({"history": [{"t": 20, "p": 0.6}, {"t": 10, "p": 0.5}, {"t": 20, "p": 0.61}]})
    assert polymarket.parse_price_history(text) == [(10, 0.5), (20, 0.61)]      # ordered, one per time
    assert polymarket.parse_price_history('{"history": []}') == []
    for bad in ('{"nothing": 1}', '{"history": [{"t": 1}]}', '{"history": [{"t": 1, "p": 1.2}]}'):
        with pytest.raises(polymarket.ParseError):
            polymarket.parse_price_history(bad)


@pytest.fixture
def listed(conn, markets):  # noqa: F811
    report = archive.ArchiveReport()
    with conn:
        for market in markets.values():
            archive.record(conn, market, SEEN, doc_id=None, report=report)
    return conn


def fetcher_for(database, tmp_path, answer, clock):
    requests = []

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/robots.txt":
            return httpx.Response(404)
        query = {k: v[0] for k, v in parse_qs(urlparse(str(request.url)).query).items()}
        requests.append(query)
        return answer(query)

    fetcher = Fetcher(database, RawStore(tmp_path / "raw"), user_agent="TestBot/1.0",
                      client=httpx.Client(transport=httpx.MockTransport(handler)),
                      sleep=lambda s: None, now=lambda: clock["now"])
    return fetcher, requests


def test_first_pass_reaches_back_and_later_passes_ask_only_for_what_is_new(listed, tmp_path):
    clock = {"now": NOW}

    def answer(query):
        start, end = int(query["startTs"]), int(query["endTs"])
        return httpx.Response(200, json={"history": [
            {"t": t, "p": 0.25} for t in (end - 7200, end - 3600, end - 30) if t >= start]})

    fetcher, requests = fetcher_for(listed, tmp_path, answer, clock)
    first = history.sync_price_history(listed, fetcher, now=NOW)
    # Only the four markets matched to a bout are read, each over the longest window allowed.
    assert (first.markets_read, first.points_added, first.warnings) == (4, 12, [])
    assert {int(q["endTs"]) - int(q["startTs"]) for q in requests} == {13 * 86400}

    del requests[:]
    later = NOW + timedelta(hours=1)
    clock["now"] = later
    second = history.sync_price_history(listed, fetcher, now=later)
    assert (second.markets_read, second.points_added) == (4, 8)                 # the two new points each
    assert {int(q["startTs"]) for q in requests} == {END - 30 + 1}             # from the last point on

    # Fighter A's price: the venue's first outcome is not always our fighter A.
    by_title = {title: (fight_id, is_a) for title, fight_id, is_a in listed.execute(
        "SELECT title, fight_id, outcome0_is_a FROM markets WHERE fight_id IS NOT NULL")}
    assert {is_a for _, is_a in by_title.values()} == {0, 1}
    for fight_id, is_a in by_title.values():
        points = history.series(listed, fight_id)
        assert len(points) == 5 and points == sorted(points, key=lambda p: p.at)
        assert {p.prob_a for p in points} == {0.25 if is_a else 0.75}
        assert len(history.series(listed, fight_id, since=NOW)) == 1


def test_a_market_that_fails_is_reported_and_the_rest_are_still_read(listed, tmp_path):
    first_token = listed.execute(
        "SELECT token0 FROM markets WHERE fight_id IS NOT NULL ORDER BY market_id").fetchone()[0]

    def answer(query):
        if query["market"] == first_token:
            return httpx.Response(200, json={"oops": True})
        return httpx.Response(200, json={"history": [{"t": END - 60, "p": 0.4}]})

    fetcher, _ = fetcher_for(listed, tmp_path, answer, {"now": NOW})
    report = history.sync_price_history(listed, fetcher, now=NOW)
    assert (report.markets_read, report.points_added, len(report.warnings)) == (3, 3, 1)
    assert "expected shape" in report.warnings[0]


def test_closed_markets_stop_being_read_two_days_after_they_close(listed, tmp_path):
    with listed:
        listed.execute("UPDATE markets SET closed_at = '2026-12-01T00:00:00Z' WHERE fight_id IS NOT NULL")
        listed.execute("UPDATE markets SET closed_at = '2026-12-05T20:00:00Z' WHERE market_id = "
                       "(SELECT MIN(market_id) FROM markets WHERE fight_id IS NOT NULL)")
    fetcher, requests = fetcher_for(
        listed, tmp_path, lambda q: httpx.Response(200, json={"history": []}), {"now": NOW})
    assert history.sync_price_history(listed, fetcher, now=NOW).markets_read == 1
    assert len(requests) == 1


def test_sync_prices_command_is_registered_and_can_skip_quiet_days(tmp_path, monkeypatch, capsys):
    with pytest.raises(SystemExit) as stop:
        cli.main(["sync-prices", "--help"])
    assert stop.value.code == 0


def test_a_card_is_near_from_the_day_before_to_the_day_after(listed):
    def near(*when):
        return history.card_is_near(listed, now=datetime(*when, tzinfo=UTC))

    assert not near(2026, 12, 10, 23, 59)                       # the card is on 2026-12-12
    assert near(2026, 12, 11, 0, 0) and near(2026, 12, 12, 20) and near(2026, 12, 13, 23, 59)
    assert not near(2026, 12, 14, 0, 0)


def test_ten_minute_timer_makes_no_request_on_a_quiet_day(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("AP_DATA_DIR", str(tmp_path))            # an empty database: no card at all
    assert cli.main(["sync-prices", "--near-card-only"]) == 0
    assert json.loads(capsys.readouterr().out) == {"skipped": "no card within a day"}
