from dataclasses import replace
from datetime import UTC, date, datetime
from pathlib import Path

import httpx
import pytest

from agentpredict import db
from agentpredict.fetch import Fetcher
from agentpredict.ingest import load, wikipedia
from agentpredict.ingest import schedule_sync as sync
from agentpredict.ingest.records import EventRecord, FighterRecord, FightRecord
from agentpredict.rawstore import RawStore

FIXTURES = Path(__file__).parent / "fixtures" / "wikipedia"
TODAY = date(2026, 12, 5)


def read(name: str) -> str:
    return (FIXTURES / name).read_text(encoding="utf-8")


@pytest.fixture
def conn(tmp_path):
    conn = db.connect(tmp_path / "t.sqlite")
    db.migrate(conn)
    return conn


@pytest.fixture
def scheduled():
    return wikipedia.parse_event_page(read("event_scheduled.html"))


@pytest.fixture
def completed():
    return wikipedia.parse_event_page(read("event_completed.html"))


def apply(conn, key, card, today=TODAY, **kwargs):
    report = sync.SyncReport()
    with conn:
        event_id = sync.apply_card(conn, key, card, today=today, report=report, **kwargs)
    return event_id, report


def count(conn, sql, *params):
    return conn.execute(f"SELECT count(*) FROM {sql}", params).fetchone()[0]


def unannounced(card):
    """The card as it read before the event: no results."""
    bouts = tuple(replace(b, outcome=None, method=None, method_detail=None, end_round=None,
                          end_time_s=None) for b in card.bouts)
    return replace(card, bouts=bouts)


def test_announced_card_becomes_scheduled_bouts(conn, scheduled):
    event_id, report = apply(conn, "UFC_335", scheduled)
    event = conn.execute("SELECT * FROM events WHERE event_id = ?", (event_id,)).fetchone()
    assert (event["name"], event["event_date"], event["status"]) == (
        "UFC 335: Oliveira vs. Lopes", "2026-12-12", "scheduled")
    assert event["location"].startswith("T-Mobile Arena, Paradise, Nevada")
    assert count(conn, "fights WHERE status = 'scheduled'") == 10
    assert count(conn, "fighters") == 20
    assert (report.bouts_scheduled, len(report.new_fighters)) == (10, 20)
    main = conn.execute("SELECT * FROM fights WHERE card_position = 1").fetchone()
    assert (main["weight_class"], main["is_title_fight"], main["scheduled_rounds"]) == (
        "Lightweight", 1, 5)
    assert conn.execute("SELECT name FROM fighters WHERE fighter_id = ?",
                        (main["fighter_a_id"],)).fetchone()[0] == "Charles Oliveira"
    undercard = conn.execute("SELECT * FROM fights WHERE card_position = 8").fetchone()
    assert (undercard["weight_class"], undercard["gender"], undercard["scheduled_rounds"]) == (
        "Women's Bantamweight", "F", 3)


def test_reapplying_the_same_card_writes_nothing(conn, scheduled):
    apply(conn, "UFC_335", scheduled)
    before = conn.total_changes
    _, report = apply(conn, "UFC_335", scheduled)
    assert conn.total_changes == before
    assert (report.bouts_scheduled, report.new_fighters, report.warnings) == (0, [], [])


def test_results_complete_the_scheduled_bouts_in_their_stored_order(conn, completed):
    before = unannounced(completed)
    # Before the fight the page listed Adesanya first; afterwards the winner comes first.
    main = before.bouts[0]
    flipped = replace(main, fighter_a=main.fighter_b, fighter_a_page=main.fighter_b_page,
                      fighter_b=main.fighter_a, fighter_b_page=main.fighter_a_page)
    before = replace(before, bouts=(flipped, *before.bouts[1:]))
    key = "UFC_Fight_Night:_Adesanya_vs._Kopylov"
    event_id, _ = apply(conn, key, before, today=date(2026, 12, 1))
    assert count(conn, "fights WHERE status = 'scheduled'") == 14

    _, report = apply(conn, key, completed)
    assert report.bouts_completed == 14 and report.new_fighters == []
    assert count(conn, "fights") == 14 and count(conn, "fights WHERE status = 'completed'") == 14
    assert conn.execute("SELECT status FROM events WHERE event_id = ?",
                        (event_id,)).fetchone()[0] == "completed"
    row = conn.execute(
        """SELECT a.name AS a, b.name AS b, f.outcome, f.method, f.end_round, f.duration_s
           FROM fights f JOIN fighters a ON a.fighter_id = f.fighter_a_id
                         JOIN fighters b ON b.fighter_id = f.fighter_b_id
           WHERE f.card_position = 1""").fetchone()
    assert tuple(row) == ("Israel Adesanya", "Roman Kopylov", "b", "U-DEC", 5, 1500)
    garry = conn.execute("SELECT outcome, method, end_round, duration_s, scheduled_rounds "
                         "FROM fights WHERE card_position = 2").fetchone()
    assert tuple(garry) == ("a", "KO/TKO", 4, 3 * 300 + 228, 5)   # round 4 implies five rounds


def test_results_posted_before_the_event_date_are_not_believed(conn, completed):
    apply(conn, "E", completed, today=date(2026, 12, 4))
    assert count(conn, "fights WHERE status = 'completed'") == 0
    assert count(conn, "events WHERE status = 'completed'") == 0


def test_a_bout_that_leaves_the_card_is_cancelled_and_its_replacement_added(conn, scheduled):
    apply(conn, "UFC_335", scheduled)
    old = scheduled.bouts[3]
    newcomer = replace(old, fighter_b="Late Replacement", fighter_b_page=None)
    revised = replace(scheduled, bouts=(*scheduled.bouts[:3], newcomer, *scheduled.bouts[4:]))
    _, report = apply(conn, "UFC_335", revised)
    assert (report.bouts_cancelled, report.bouts_scheduled) == (1, 1)
    assert report.new_fighters == ["Late Replacement"]
    assert count(conn, "fights WHERE status = 'cancelled'") == 1
    assert count(conn, "fights WHERE status = 'scheduled'") == 10
    # If the original pairing is restored, the cancelled bout is revived, not duplicated.
    _, report = apply(conn, "UFC_335", scheduled)
    assert count(conn, "fights") == 11
    assert count(conn, "fights WHERE status = 'scheduled'") == 10
    assert report.bouts_cancelled == 1


def test_a_gutted_page_cancels_nothing(conn, scheduled):
    apply(conn, "UFC_335", scheduled)
    _, report = apply(conn, "UFC_335", replace(scheduled, bouts=scheduled.bouts[:3]))
    assert report.bouts_cancelled == 0 and count(conn, "fights WHERE status = 'cancelled'") == 0
    assert "damaged page" in report.warnings[0]
    _, report = apply(conn, "UFC_335", replace(scheduled, bouts=()))
    assert count(conn, "fights WHERE status = 'scheduled'") == 10 and report.warnings


def test_fighter_gaining_an_article_and_event_gaining_a_title_keep_their_identity(conn, scheduled):
    early = replace(
        scheduled, title="UFC 335",
        bouts=tuple(replace(b, fighter_a_page=None, fighter_b_page=None) for b in scheduled.bouts))
    first_id, _ = apply(conn, "title:ufc-335", early)
    second_id, report = apply(conn, "UFC_335", scheduled, live_keys={"UFC_335"})
    assert second_id == first_id
    assert count(conn, "events") == 1 and count(conn, "fighters") == 20 and count(conn, "fights") == 10
    assert report.new_fighters == [] and report.bouts_scheduled == 0
    assert conn.execute("SELECT name FROM events").fetchone()[0] == "UFC 335: Oliveira vs. Lopes"
    keys = {r[0] for r in conn.execute(
        """SELECT source_key FROM fighter_xref x JOIN fighters f USING (fighter_id)
           WHERE f.name = 'Diego Lopes'""")}
    assert keys == {"name:diego lopes", "Diego_Lopes_(fighter)"}


def test_two_events_on_one_date_are_not_merged_while_both_are_listed(conn, scheduled):
    apply(conn, "UFC_335", scheduled, live_keys={"UFC_335", "Other_Card"})
    other = replace(scheduled, title="Other Card", bouts=())
    other_id, _ = apply(conn, "Other_Card", other, live_keys={"UFC_335", "Other_Card"})
    assert count(conn, "events") == 2
    assert other_id != load.resolve(conn, "event", "wikipedia", "UFC_335")


def test_card_attaches_to_fighters_and_bouts_already_held_from_the_stats_source(conn, completed):
    stats = [("s1", "Israel Adesanya", 185.0), ("s2", "Roman Kopylov", 185.0),
             ("s3", "JunYong Park", 185.0), ("s4", "Marco Tulio", 185.0)]
    for key, name, weight in stats:
        load.upsert_fighter(conn, FighterRecord("ufcstats", key, name, weight_lb=weight))
    load.upsert_event(conn, EventRecord("ufcstats", "ev-old", "UFC 300", date(2026, 6, 1)))
    load.upsert_fight(conn, FightRecord("ufcstats", "f-old", "ev-old", "s3", "s4", outcome="a",
                                        method="U-DEC", end_round=3, end_time_s=300,
                                        time_format="3 Rnd (5-5-5)"))
    load.upsert_event(conn, EventRecord("ufcstats", "ev", "UFC Fight Night: Adesanya vs. Kopylov",
                                        date(2026, 12, 5)))
    load.upsert_fight(conn, FightRecord("ufcstats", "f1", "ev", "s1", "s2", outcome="b",
                                        method="U-DEC", end_round=5, end_time_s=300,
                                        time_format="5 Rnd (5-5-5-5-5)"))
    event_id, report = apply(conn, "UFC_Fight_Night:_Adesanya_vs._Kopylov", completed)
    assert event_id == load.resolve(conn, "event", "ufcstats", "ev")
    assert count(conn, "fights WHERE event_id = ?", event_id) == 14        # main event not doubled
    assert count(conn, "fighters") == 4 + 28 - 4
    assert report.loose_matches == ["Park Jun-yong → JunYong Park (reordered)"]
    assert count(conn, "data_discrepancies") == 0                           # the sources agree
    assert report.bouts_completed == 13                                     # all but the one held


def test_disagreement_with_the_stats_source_is_queued(conn, completed):
    for key, name in [("s1", "Israel Adesanya"), ("s2", "Roman Kopylov")]:
        load.upsert_fighter(conn, FighterRecord("ufcstats", key, name))
    load.upsert_event(conn, EventRecord("ufcstats", "ev", "Adesanya vs. Kopylov", date(2026, 12, 5)))
    load.upsert_fight(conn, FightRecord("ufcstats", "f1", "ev", "s1", "s2", outcome="a",
                                        method="S-DEC", end_round=5, end_time_s=300,
                                        time_format="5 Rnd (5-5-5-5-5)"))
    apply(conn, "W", completed)
    queued = {(r["field"], r["held_value"], r["other_value"])
              for r in conn.execute("SELECT * FROM data_discrepancies")}
    assert queued == {("outcome", "a", "b"), ("method", "S-DEC", "U-DEC")}
    assert conn.execute("SELECT outcome FROM fights WHERE card_position = 1").fetchone()[0] == "a"


# ── the whole pass, over a scripted network ─────────────────────────────────


class Site:
    def __init__(self, tmp_path, conn):
        self.pages = {"/wiki/List_of_UFC_events": read("event_list.html"),
                      "/wiki/UFC_335": read("event_scheduled.html")}
        self.requested: list[str] = []

        def handler(request: httpx.Request) -> httpx.Response:
            if request.url.path == "/robots.txt":
                return httpx.Response(404)
            self.requested.append(request.url.path)
            body = self.pages.get(request.url.path)
            return httpx.Response(200, text=body) if body else httpx.Response(404)

        self.fetcher = Fetcher(
            conn, RawStore(tmp_path / "raw"), user_agent="TestBot/1.0",
            client=httpx.Client(transport=httpx.MockTransport(handler)),
            sleep=lambda s: None, now=lambda: datetime(2026, 12, 5, 12, tzinfo=UTC))


def test_full_pass_reads_the_list_then_each_card(tmp_path, conn):
    site = Site(tmp_path, conn)
    report = sync.sync_schedule(conn, site.fetcher, today=TODAY, max_age=None)
    assert report.events_listed == 9
    assert count(conn, "events WHERE status = 'scheduled'") == 9
    assert count(conn, "fights WHERE status = 'scheduled'") == 10
    assert report.pages_read == 1
    assert all("404" in w or "HTTP" in w for w in report.warnings)       # articles not in the fixture
    ufc335 = conn.execute("SELECT source_doc_id FROM events WHERE name LIKE 'UFC 335%'").fetchone()
    assert ufc335[0] is not None                                          # provenance recorded

    # A later pass: the event has happened and one far-off event was pulled.
    site.pages["/wiki/UFC_335"] = read("event_completed.html").replace("2026-12-05", "2026-12-12")
    listing = wikipedia.parse_event_list(site.pages["/wiki/List_of_UFC_events"])
    furthest = max(listing, key=lambda e: e.event_date)
    assert furthest.page is None
    site.pages["/wiki/List_of_UFC_events"] = _without_row(
        site.pages["/wiki/List_of_UFC_events"], furthest.title)
    later = Site(tmp_path, conn)
    later.pages = site.pages
    later.fetcher = Fetcher(
        conn, RawStore(tmp_path / "raw"), user_agent="TestBot/1.0",
        client=later.fetcher._client, sleep=lambda s: None,
        now=lambda: datetime(2026, 12, 13, 12, tzinfo=UTC))
    report = sync.sync_schedule(conn, later.fetcher, today=date(2026, 12, 13),
                                max_age=sync.timedelta(0))
    assert later.requested[1] == "/wiki/UFC_335"                          # overdue results first
    assert report.events_cancelled == 1
    assert count(conn, "events WHERE status = 'cancelled'") == 1
    assert count(conn, "events WHERE status = 'completed'") == 1


def _without_row(html: str, title: str) -> str:
    start = html.rindex("<tr", 0, html.index(title))
    end = html.index("</tr>", start) + len("</tr>")
    return html[:start] + html[end:]


def test_a_result_seen_without_the_prior_card_does_not_store_the_winner_first(conn, completed):
    apply(conn, "E", completed)
    outcomes = [r[0] for r in conn.execute("SELECT outcome FROM fights ORDER BY card_position")]
    assert set(outcomes) == {"a", "b"}                 # order follows the names, not the result
    winners = {r[0] for r in conn.execute(
        """SELECT w.name FROM fights f JOIN fighters w ON w.fighter_id =
               CASE f.outcome WHEN 'a' THEN f.fighter_a_id ELSE f.fighter_b_id END""")}
    assert winners == {b.fighter_a for b in completed.bouts}
