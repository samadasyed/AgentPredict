from datetime import UTC, date, datetime

import pytest
from fastapi.testclient import TestClient

from agentpredict import db, ledger
from agentpredict.config import Settings
from agentpredict.ingest import load
from agentpredict.ingest.records import EventRecord, FighterRecord, FightRecord
from agentpredict.ratings import store
from agentpredict.web import charts, fmt
from agentpredict.web.app import create_app

TODAY = date(2026, 12, 6)


def fighter(conn, key, name, **attrs):
    return load.upsert_fighter(conn, FighterRecord("src", key, name, **attrs))


@pytest.fixture
def conn(tmp_path):
    conn = db.connect(tmp_path / "agentpredict.sqlite")
    db.migrate(conn)
    with conn:
        fighter(conn, "ali", "Ali Alpha", stance="Orthodox", height_in=70.0, nickname="The <b>Best</b>")
        fighter(conn, "bob", "Bob Bravo", reach_in=72.0)
        fighter(conn, "cy", "Cyríl Charlie")
        fighter(conn, "dan", "Dan Delta")
        load.upsert_event(conn, EventRecord("src", "e1", "UFC 1: Old Card", date(2026, 6, 1),
                                            "Las Vegas"))
        load.upsert_event(conn, EventRecord("src", "e2", "UFC 2: Middle Card", date(2026, 9, 1)))
        load.upsert_event(conn, EventRecord("src", "e3", "UFC 3: Next Card", date(2026, 12, 12),
                                            "Paris", status="scheduled"))
        done = {"method": "KO/TKO", "end_round": 2, "end_time_s": 61,
                "time_format": "3 Rnd (5-5-5)", "bout_label": "Lightweight Bout"}
        load.upsert_fight(conn, FightRecord("src", "f1", "e1", "ali", "bob", outcome="a", **done))
        load.upsert_fight(conn, FightRecord("src", "f2", "e1", "cy", "dan", outcome="b", **done))
        load.upsert_fight(conn, FightRecord("src", "f3", "e2", "ali", "dan", outcome="a", **done))
        load.upsert_fight(conn, FightRecord("src", "f4", "e3", "ali", "cy", status="scheduled",
                                            card_position=1, bout_label="UFC Lightweight Title Bout",
                                            time_format="5 Rnd (5-5-5-5-5)"))
        load.upsert_fight(conn, FightRecord("src", "f5", "e3", "bob", "dan", status="scheduled",
                                            card_position=2, bout_label="Lightweight Bout"))
        f4 = load.resolve(conn, "fight", "src", "f4")
        conn.execute(
            """INSERT INTO markets (venue, venue_market_id, venue_slug, title, outcome0, outcome1,
                                    fight_id, outcome0_is_a, first_seen_at, last_seen_at)
               VALUES ('polymarket', 'c1', 'slug-1', 't', 'Cyril Charlie', 'Ali Alpha', ?, 0,
                       '2026-12-06T00:00:00Z', '2026-12-06T00:00:00Z')""", (f4,))
        conn.execute(
            """INSERT INTO market_snapshots (market_id, observed_at, best_bid, best_ask, volume)
               VALUES (1, '2026-12-06T05:00:00Z', 0.29, 0.31, 25000)""")
    store.rebuild(conn, as_of=TODAY)
    return conn


@pytest.fixture
def client(tmp_path, conn):
    app = create_app(Settings(data_dir=tmp_path, user_agent="t"), base_url="https://example.test",
                     today=lambda: TODAY)
    return TestClient(app)


def test_menu_order(client):
    menu = client.get("/").text.split('<nav aria-label="Main">')[1].split("</nav>")[0]
    order = [menu.index(f">{label}</a>") for label in
             ("Events", "Ratings", "Scoreboard", "Fighters", "How it works")]
    assert order == sorted(order)


def test_home_leads_with_the_next_card_and_its_numbers(client):
    page = client.get("/")
    assert page.status_code == 200
    assert "UFC 3: Next Card" in page.text and "Ratings only" in page.text
    assert page.text.count('class="pbar') == 2                      # one bar per scheduled bout
    assert ">70%<" in page.text                                     # market: 1 - 0.30, for Ali
    assert "UFC 2: Middle Card" in page.text                        # latest results
    assert "max-age=60" in page.headers["cache-control"]
    assert "frame-ancestors 'none'" in page.headers["content-security-policy"]
    assert page.headers["x-content-type-options"] == "nosniff"


def test_event_pages_show_forecasts_or_results(client):
    upcoming = client.get("/events/ufc-3-next-card")
    assert "Ali Alpha" in upcoming.text and 'class="pbar' in upcoming.text
    assert '"@type": "SportsEvent"' in upcoming.text
    past = client.get("/events/ufc-1-old-card")
    assert "def." in past.text and "KO/TKO" in past.text and 'class="pbar' not in past.text
    assert client.get("/events/no-such-event").status_code == 404
    assert "UFC 1: Old Card" in client.get("/events?year=2026").text


def test_bout_page_has_one_canonical_address(client):
    url = "/events/ufc-3-next-card/ali-alpha-vs-cyril-charlie"
    page = client.get(url)
    assert page.status_code == 200
    assert f'<link rel="canonical" href="https://example.test{url}">' in page.text
    assert "Polymarket" in page.text and "Ratings only" in page.text and "title bout" in page.text
    assert "2–0–0" in page.text                                     # Ali's record before this bout
    flipped = client.get("/events/ufc-3-next-card/cyril-charlie-vs-ali-alpha", follow_redirects=False)
    assert (flipped.status_code, flipped.headers["location"]) == (301, url)
    assert client.get("/events/ufc-3-next-card/ali-alpha-vs-nobody").status_code == 404


def test_completed_bout_page_states_the_result(client):
    page = client.get("/events/ufc-1-old-card/ali-alpha-vs-bob-bravo")
    assert "<b>Ali Alpha</b> won by ko/tko" in page.text and "round 2 at 1:01" in page.text


def freeze(conn, key, forecaster, prob_a, *when):
    ledger.append(conn, fight_id=load.resolve(conn, "fight", "src", key), forecaster=forecaster,
                  prob_a=prob_a, issued_at=datetime(*when, tzinfo=UTC))
    conn.commit()


def test_ledger_forecast_replaces_the_rating_estimate(client, conn):
    freeze(conn, "f4", "model/v1", 0.81, 2026, 12, 8, 15)
    freeze(conn, "f4", "model/v1", 0.2, 2026, 12, 12, 18)           # after the lock: ignored
    page = client.get("/events/ufc-3-next-card/ali-alpha-vs-cyril-charlie")
    assert "In-House AI Model (v1)" in page.text and "locked in Dec 8, 15:00 UTC" in page.text
    assert ">81%<" in page.text and "results-only baseline" not in page.text
    assert "Locked-in picks" in page.text


def test_scoreboard_grades_only_forecasts_frozen_before_the_lock(client, conn):
    assert "Nothing scored yet" in client.get("/scoreboard").text
    # Ali beat Dan on 2026-09-01 (bout f3).
    freeze(conn, "f3", "model/v1", 0.8, 2026, 8, 30, 12)
    freeze(conn, "f3", "market/polymarket", 0.4, 2026, 9, 1, 11)
    freeze(conn, "f3", "model/v1", 0.99, 2026, 9, 2, 0)             # after the fight: must not count
    page = client.get("/scoreboard").text
    assert "0.223" in page                                          # -ln(0.8), not -ln(0.99)
    assert page.index("In-House AI Model (v1)") < page.index(">Polymarket<")      # sorted by log loss
    assert "100.0%" in page and "0.0%" in page


def test_fighter_page(client):
    page = client.get("/fighters/ali-alpha")
    assert page.status_code == 200 and "2–0–0" in page.text
    assert "The &lt;b&gt;Best&lt;/b&gt;" in page.text and "<b>Best</b>" not in page.text
    assert 'class="chart rating-chart"' in page.text and "next" in page.text
    assert '<meta name="robots" content="noindex">' not in page.text
    thin = client.get("/fighters/bob-bravo")                        # one completed bout
    assert '<meta name="robots" content="noindex">' in thin.text
    assert client.get("/fighters/nobody").status_code == 404


def test_rankings_and_unknown_division(client):
    page = client.get("/rankings/lightweight")
    assert page.status_code == 200
    assert page.text.index("Ali Alpha") < page.text.index("Dan Delta") < page.text.index("Bob Bravo")
    assert client.get("/rankings").status_code == 200
    assert client.get("/rankings/openweight").status_code == 404


def test_search_ignores_accents_and_is_not_indexed(client):
    page = client.get("/search", params={"q": "cyril"})
    assert "Cyríl Charlie" in page.text and '<meta name="robots" content="noindex">' in page.text
    assert "Nothing matches" in client.get("/search", params={"q": "zzzz"}).text
    assert "UFC 2: Middle Card" in client.get("/search", params={"q": "middle"}).text
    hostile = client.get("/search", params={"q": '"><script>alert(1)</script>'})
    assert "<script>alert(1)</script>" not in hostile.text


def test_machine_readable_endpoints(client):
    robots = client.get("/robots.txt").text
    assert "Disallow: /search" in robots and "Sitemap: https://example.test/sitemap.xml" in robots
    sitemap = client.get("/sitemap.xml").text
    assert "https://example.test/events/ufc-3-next-card/ali-alpha-vs-cyril-charlie" in sitemap
    assert "/fighters/ali-alpha<" in sitemap and "/fighters/bob-bravo<" not in sitemap
    assert client.get("/healthz").json()["status"] == "ok"
    assert client.get("/nowhere").status_code == 404
    css = client.get("/static/site.css", params={"v": "x"})
    assert "immutable" in css.headers["cache-control"]


def test_probability_formatting():
    assert (fmt.pct(0.999), fmt.pct(0.001), fmt.pct(0.585), fmt.pct(None)) == ("99%", "1%", "58%", "–")
    assert fmt.gloss(0.62) == "about 3 in 5" and fmt.gloss(0.5) == "about 1 in 2"
    assert fmt.gloss(0.67) == "about 2 in 3" and fmt.gloss(0.97) == "a near certainty"
    assert fmt.height(70) == "5′10″" and fmt.clock(61) == "1:01" and fmt.money(25000) == "$25K"


def test_bars_escape_names_and_keep_shares_in_range():
    bar = str(charts.prob_bar(0.58, 'A "x" <y>', "B"))
    assert "&lt;y&gt;" in bar and "<y>" not in bar and 'width="58.0%"' in bar
    assert 'width="99.0%"' in str(charts.prob_bar(1.0, "A", "B"))
    block = str(charts.prob_block(0.95, "A", "B"))
    assert ">95%<" in block and ">5%<" not in block                 # too narrow to label
    assert str(charts.prob_bar(None, "A", "B")).startswith("<span")


def test_ratings_come_from_the_stored_tables(client, conn):
    from agentpredict.web.ratings import Ratings

    ratings = Ratings(conn)
    ali, bob, cy, dan = (conn.execute("SELECT fighter_id FROM fighters WHERE slug = ?",
                                      (slug,)).fetchone()[0]
                         for slug in ("ali-alpha", "bob-bravo", "cyril-charlie", "dan-delta"))
    assert ratings.rating(ali) > 1500 > ratings.rating(bob)
    assert ratings.peak(ali) == ratings.rating(ali)
    history = ratings.history(ali)
    assert len(history) == 2
    first = min(history.values(), key=lambda point: point.fight_id)
    assert first.pre == 1500 and first.win_prob == pytest.approx(0.5)
    assert ratings.predict(ali, cy) > 0.5 > ratings.predict(cy, ali)
    assert ratings.predict(ali, 999_999) > 0.5              # an unrated newcomer starts at 1,500
    ranked = ratings.rankings("Lightweight")
    assert [row.fighter_id for row in ranked][0] == ali and len(ranked) == 4
    assert all(row.booked for row in ranked)
    assert ratings.rank_of(ali) == (1, "Lightweight") and ratings.rank_of(999_999) is None


def test_a_booked_fighter_is_listed_in_the_division_of_the_next_bout(conn):
    from agentpredict.web.ratings import Ratings

    conn.execute("UPDATE fights SET weight_class = 'Welterweight' "
                 "WHERE status = 'scheduled' AND fight_id = "
                 "(SELECT MAX(fight_id) FROM fights WHERE status = 'scheduled')")
    conn.execute("UPDATE fighter_current_rating SET is_active = 0")
    conn.commit()
    ratings = Ratings(conn)
    assert len(ratings.rankings("Welterweight")) == 2       # the two fighters moving up
    assert len(ratings.rankings("Lightweight")) == 2        # booked, so listed despite the layoff


def test_bout_page_shows_what_moved_the_model(client, conn):
    key = "f4"
    fight_id = load.resolve(conn, "fight", "src", key)
    ledger.append(conn, fight_id=fight_id, forecaster="model/logistic-v1", prob_a=0.62,
                  detail={"factors": {"Ratings": 0.61, "Age": -0.2, "Reach and height": 0.004}},
                  issued_at=datetime(2026, 12, 6, 7, 0, tzinfo=UTC))
    conn.commit()

    page = client.get("/events/ufc-3-next-card/ali-alpha-vs-cyril-charlie").text

    assert "Why the model leans this way" in page
    ratings_row, age_row, reach_row = (page.index(name) for name in
                                       ("<td>Ratings</td>", "<td>Age</td>",
                                        "<td>Reach and height</td>"))
    assert ratings_row < age_row < reach_row                 # largest effect first
    assert 'aria-label="toward Ali Alpha"' in page and 'aria-label="toward Cyríl Charlie"' in page
    assert 'aria-label="no lean"' in page and "15 pts" in page and "5 pts" in page


def test_factor_bars_grow_from_the_centre_toward_the_favoured_side():
    toward_a = charts.factor_bar(0.4, 0.8, "A", "B")
    toward_b = charts.factor_bar(-0.8, 0.8, "A", "B")
    assert 'class="fa" x="25.0%"' in toward_a and 'width="25.0%"' in toward_a
    assert 'class="fb" x="50%"' in toward_b and 'width="50.0%"' in toward_b
    assert "<rect" not in charts.factor_bar(0.001, 0.8, "A", "B")
    assert 'width="50.0%"' in charts.factor_bar(3.0, 0.8, "A & <b>", "B")      # clipped
    assert "A &amp; &lt;b&gt;" in charts.factor_bar(3.0, 0.8, "A & <b>", "B")


def test_methodology_reports_the_backtest_including_the_loss_to_the_market(client, conn):
    assert "How it has done in testing" not in client.get("/methodology").text   # nothing stored

    fights = [row[0] for row in conn.execute(
        "SELECT fight_id FROM fights WHERE status = 'completed' ORDER BY fight_id")]
    conn.execute("UPDATE events SET event_date = '2024-06-01' WHERE slug = 'ufc-1-old-card'")
    conn.execute("UPDATE events SET event_date = '2025-09-01' WHERE slug = 'ufc-2-middle-card'")
    for fight_id in fights:
        for model, prob in (("model/logistic-v1", 0.7), ("model/glicko", 0.55),
                            ("market/close", 0.8)):
            conn.execute("INSERT INTO backtest_forecasts (fight_id, model, prob_a) "
                         "VALUES (?, ?, ?)", (fight_id, model, prob))
    conn.commit()

    from agentpredict.web import queries
    development, blind = queries.backtest_record(conn)
    assert (development.title, blind.title) == ("Development", "Blind test")
    assert [row.n for row in development.all_bouts] == [2, 2]       # f1 (a won), f2 (b won)
    assert development.all_bouts[0].accuracy == 0.5
    assert [row.label for row in blind.priced] == ["Betting odds at fight time", "In-House AI Model"]
    assert blind.priced[0].log_loss < blind.priced[1].log_loss      # f3: a won, market at 0.8

    page = client.get("/methodology").text
    assert "The model does not beat the betting market" in page
    assert page.count('class="chart calibration"') == 2 and "Blind test" in page


def test_the_downloaded_ledger_verifies_with_the_public_script(client, conn, tmp_path):
    import runpy
    from pathlib import Path
    from types import SimpleNamespace

    import agentpredict.web

    script = Path(agentpredict.web.__file__).parent / "static" / "verify_ledger.py"
    verifier = SimpleNamespace(**runpy.run_path(str(script)))      # leaves no bytecode behind

    freeze(conn, "f4", "model/logistic-v1", 0.6123456789, 2026, 12, 6, 7)
    freeze(conn, "f4", "market/polymarket", 0.7, 2026, 12, 6, 8)
    first, head = (entry.entry_hash for entry in ledger.entries(conn))

    response = client.get("/ledger.jsonl")
    assert response.headers["content-type"].startswith("application/x-ndjson")
    lines = response.text.splitlines()
    assert len(lines) == 2 and '"prob_a": "0.612346"' in lines[0]
    assert '"fighter_a": "Ali Alpha"' in lines[0]

    assert verifier.verify(lines, [first]) == (2, head)
    with pytest.raises(ValueError, match="content does not match"):
        verifier.verify([lines[0].replace("0.612346", "0.912346"), lines[1]])
    with pytest.raises(ValueError, match="does not follow"):
        verifier.verify([lines[1]])
    with pytest.raises(ValueError, match="not in this ledger"):
        verifier.verify(lines, ["f" * 64])

    saved = tmp_path / "ledger.jsonl"
    saved.write_text(response.text, encoding="utf-8")
    assert verifier.main([str(saved), "--expect", first]) == 0
    assert verifier.main([str(saved), "--expect", "0" * 64]) == 1
    assert "/ledger.jsonl" in client.get("/scoreboard").text


def test_a_folder_among_the_static_files_does_not_break_the_site(tmp_path, conn, monkeypatch):
    from agentpredict.web import app as web_app

    static = tmp_path / "web" / "static"
    (static / "__pycache__").mkdir(parents=True)
    (static / "site.css").write_text("body{}")
    monkeypatch.setattr(web_app, "HERE", tmp_path / "web")
    assert len(web_app._asset_version()) == 10


def test_report_card_page_reads_the_stored_card(client, conn):
    from agentpredict import grading

    assert client.get("/events/ufc-2-middle-card/report").status_code == 404      # nothing stored
    freeze(conn, "f3", "model/logistic-v1", 0.30, 2026, 8, 31, 9)       # Ali won: a miss
    freeze(conn, "f3", "market/polymarket", 0.65, 2026, 8, 31, 10)
    report = grading.grade_due(conn, now=datetime(2026, 12, 6, 12, tzinfo=UTC))
    assert report.cards_stored == ["UFC 2: Middle Card (revision 1)"]

    page = client.get("/events/ufc-2-middle-card/report")
    assert page.status_code == 200
    text = page.text
    assert "Polymarket picked the winner in the one fight." in text
    assert "The In-House AI Model missed the winner in the one fight." in text
    assert "On the one fight both picked, Polymarket was closer than the In-House AI Model." in text
    assert "One card does not prove much" in text
    assert 'missed: </span>30%</td>' in text and '<td class="num strong">65%</td>' in text
    assert ">Market</th>" in text and ">AI Model</th>" in text              # short column headings
    assert "The In-House AI Model gave Ali Alpha a 30% chance against Dan Delta. Ali Alpha won by knockout." in text
    assert 'rel="canonical" href="https://example.test/events/ufc-2-middle-card/report"' in text
    entry = conn.execute("SELECT entry_hash FROM forecasts ORDER BY forecast_id").fetchone()[0]
    assert entry[:16] in text                                            # traceable to the ledger

    assert 'href="/events/ufc-2-middle-card/report"' in client.get("/events/ufc-2-middle-card").text
    board = client.get("/scoreboard").text
    assert "Report cards" in board and "Polymarket 1 of 1 · In-House AI Model 0 of 1" in board
    assert "/events/ufc-2-middle-card/report</loc>" in client.get("/sitemap.xml").text
    assert "Report card" not in client.get("/events/ufc-1-old-card").text          # no card, no link


def test_report_card_text_follows_the_numbers():
    from agentpredict.grading import StoredCard
    from agentpredict.web import reportcard

    def card(forecasters, head_to_head=(), bouts=()):
        return StoredCard(1, 1, "2026-12-13T09:00:00Z", {
            "event": {"event_id": 1, "slug": "e", "name": "E", "date": "2026-12-12"},
            "lock": "2026-12-12T12:00:00Z", "bouts": list(bouts),
            "forecasters": list(forecasters), "head_to_head": list(head_to_head)}, "0" * 64)

    def bout(fight_id, graded=True):
        return {"fight_id": fight_id, "a": {"name": "A", "slug": "a"}, "b": {"name": "B", "slug": "b"},
                "weight_class": None, "status": "completed", "outcome": "a" if graded else "draw",
                "method": "U-DEC", "end_round": 3, "end_time_s": 300, "graded": graded,
                "why_not": None if graded else "draw", "forecasts": []}

    model = {"forecaster": "model/logistic-v1", "bouts": 3, "credit": 2.5, "accuracy": 0.833333,
             "log_loss": 0.61234, "brier": 0.2}
    market = {"forecaster": "market/polymarket", "bouts": 2, "credit": 1.0, "accuracy": 0.5,
              "log_loss": 0.7, "brier": 0.25}
    pair = {"first": "market/polymarket", "second": "model/logistic-v1", "bouts": 2,
            "first_log_loss": 0.7, "second_log_loss": 0.55, "first_closer": 0, "second_closer": 2}
    view = reportcard.view(card([model, market], [pair], [bout(1), bout(2), bout(3), bout(4, False)]))

    assert reportcard.chance(0.498) == "49.8%" and reportcard.chance(0.5) == "50%"
    assert reportcard.chance(0.47) == "47%"
    assert view.sentences[0] == "The In-House AI Model picked 2.5 of 3 winners."
    assert view.sentences[1] == "Polymarket had picks on 2 of the 3 fights and got 1 right."
    assert view.sentences[2] == ("On the 2 fights both picked, the In-House AI Model was closer than "
                                 "Polymarket: it gave the winner the better chance in 2 of them.")
    assert [b["why_not"] for b in view.ungraded] == ["draw"]
    assert len(view.bouts) == 3 and view.misses == []

    level = {**pair, "first_log_loss": 0.6, "second_log_loss": 0.6002}
    assert "were equally close" in reportcard.view(card([model, market], [level])).sentences[2]
    assert reportcard.view(card([])).sentences[0].startswith("No fight on this card could be scored")


def test_fighter_index_lists_everyone_by_family_name_with_ufc_records(client):
    page = client.get("/fighters")
    assert page.status_code == 200
    text = page.text
    assert "4 fighters who have fought in the UFC" in text
    assert text.count('aria-current="page">A<') == 1 and ">Fighters</a>" in text
    assert 'href="/fighters/ali-alpha">Ali Alpha</a>' in text and "Bob Bravo" not in text
    assert ">2–0<" in text                                              # Ali won both
    assert "Dec 12" in text                                             # and is booked next

    d = client.get("/fighters?letter=D").text                           # case does not matter
    assert "Dan Delta" in d and ">1–1<" in d
    assert 'rel="canonical" href="https://example.test/fighters?letter=d"' in d
    assert "Ali Alpha" in client.get("/fighters?letter=zzz").text       # unknown letter: first page
    assert "/fighters?letter=b</loc>" in client.get("/sitemap.xml").text


def test_feed_and_calendar_carry_the_schedule_and_report_cards(client, conn):
    from xml.etree import ElementTree

    from agentpredict import grading

    freeze(conn, "f3", "model/logistic-v1", 0.8, 2026, 8, 31, 9)
    grading.grade_due(conn, now=datetime(2026, 12, 6, 12, tzinfo=UTC))

    feed = client.get("/feed.xml")
    assert feed.headers["content-type"].startswith("application/atom+xml")
    ns = {"a": "http://www.w3.org/2005/Atom"}
    root = ElementTree.fromstring(feed.text)                             # well-formed XML
    titles = [e.findtext("a:title", namespaces=ns) for e in root.findall("a:entry", ns)]
    assert titles == ["Report card: UFC 2: Middle Card", "UFC 3: Next Card"]
    first = root.find("a:entry", ns)
    assert first.find("a:link", ns).get("href") == "https://example.test/events/ufc-2-middle-card/report"
    assert first.findtext("a:summary", namespaces=ns) == "In-House AI Model picked 1 of 1 winners."
    assert "headlined by Ali Alpha vs. Cyríl Charlie" in feed.text
    assert root.findtext("a:updated", namespaces=ns).endswith("Z")

    cal = client.get("/calendar.ics")
    assert cal.headers["content-type"].startswith("text/calendar")
    lines = cal.text.split("\r\n")
    assert lines[0] == "BEGIN:VCALENDAR" and lines[-2] == "END:VCALENDAR"
    assert "DTSTART;VALUE=DATE:20261212" in lines and "DTEND;VALUE=DATE:20261213" in lines
    assert "SUMMARY:UFC 3: Next Card" in lines and "LOCATION:Paris" in lines
    assert cal.text.count("BEGIN:VEVENT") == 1                           # past cards are not listed
    assert all(len(line.encode()) <= 75 for line in lines)
    assert 'type="application/atom+xml"' in client.get("/").text
    assert "/calendar.ics" in client.get("/events").text


def test_calendar_text_is_escaped_and_long_lines_folded():
    from agentpredict.web import feeds

    assert feeds._ics_text("Paris, France; Accor\nArena") == r"Paris\, France\; Accor\nArena"
    folded = feeds._fold("DESCRIPTION:" + "é" * 80)
    assert all(len(part.encode()) <= 75 for part in folded.split("\r\n"))
    assert folded.replace("\r\n ", "") == "DESCRIPTION:" + "é" * 80


def test_home_leads_with_the_report_card_for_three_days_after_a_card(tmp_path, conn):
    from agentpredict import grading

    freeze(conn, "f3", "model/logistic-v1", 0.30, 2026, 8, 31, 9)       # Ali won: a miss
    freeze(conn, "f3", "market/polymarket", 0.65, 2026, 8, 31, 10)
    grading.grade_due(conn, now=datetime(2026, 9, 2, 12, tzinfo=UTC))

    def home(on):
        app = create_app(Settings(data_dir=tmp_path, user_agent="t"),
                         base_url="https://example.test", today=lambda: on)
        return TestClient(app).get("/").text

    after = home(date(2026, 9, 3))
    assert after.count("<h1") == 1
    assert '<h1 id="graded"><a href="/events/ufc-2-middle-card/report">UFC 2: Middle Card</a></h1>' in after
    assert after.index('id="graded"') < after.index('id="next"')        # grades first, next card below
    assert "Polymarket picked the winner in the one fight." in after
    assert "One card does not prove much" not in after                    # the closing line stays on the report
    assert "Biggest miss:" in after and "In-House AI Model" in after

    later = home(date(2026, 9, 5))                                      # day four: next card leads again
    assert 'id="graded"' not in later and '<h1 id="next">' in later


def test_the_typeface_is_served_from_the_site_itself(client):
    import re
    from pathlib import Path

    import agentpredict.web as web

    static = Path(web.__file__).parent / "static"
    css = (static / "site.css").read_text()
    files = re.findall(r'url\("(fonts/[^"]+)"\)', css)
    assert len(files) == 2 and all((static / f).is_file() for f in files)
    assert "http" not in "".join(re.findall(r"url\([^)]*\)", css))       # nothing loaded from elsewhere
    assert "SIL Open Font License" in (static / "fonts" / "OFL.txt").read_text()

    font = client.get(f"/static/{files[0]}")
    assert font.status_code == 200 and font.content[:4] == b"wOF2"
    assert "immutable" in font.headers["cache-control"]
    home = client.get("/").text
    assert f'rel="preload" href="/static/{files[0]}" as="font" type="font/woff2" crossorigin' in home


def test_pages_name_a_favicon_that_exists(client):
    assert 'rel="icon" href="/static/favicon.svg?v=' in client.get("/").text
    icon = client.get("/static/favicon.svg")
    assert icon.status_code == 200 and icon.headers["content-type"].startswith("image/svg+xml")


def test_price_history_shows_as_a_chart_on_the_bout_and_a_sparkline_on_the_card(client, conn):
    bout = "/events/ufc-3-next-card/ali-alpha-vs-cyril-charlie"
    assert 'id="trend"' not in client.get(bout).text                    # no series yet: no chart
    assert "7-day trend" not in client.get("/").text

    market_id, is_a = conn.execute("SELECT market_id, outcome0_is_a FROM markets").fetchone()
    start = int(datetime(2026, 12, 1, tzinfo=UTC).timestamp())
    with conn:
        conn.executemany("INSERT INTO market_price_history (market_id, t, price0) VALUES (?, ?, ?)",
                         [(market_id, start + i * 21600, 0.30 + i * 0.01) for i in range(20)])
    freeze(conn, "f4", "model/v1", 0.81, 2026, 12, 3, 15)

    page = client.get(bout).text
    assert 'id="trend"' in page and 'class="chart price-chart"' in page
    last = 0.30 + 19 * 0.01
    assert f"Polymarket <b>{round((last if is_a else 1 - last) * 100)}%</b>" in page
    assert "In-House AI Model (v1) <b>81%</b>" in page and 'class="series model"' in page

    home = client.get("/").text
    assert "7-day trend" in home and home.count('class="spark"') == 1   # only the bout with a market
    assert f'href="{bout}#trend"' in home
    assert 'class="spark"' in client.get("/events/ufc-3-next-card").text


def test_only_pages_about_upcoming_fights_refresh_themselves(client):
    def live(path):
        return 'data-live="60"' in client.get(path).text

    assert live("/") and live("/events/ufc-3-next-card")
    assert live("/events/ufc-3-next-card/ali-alpha-vs-cyril-charlie")
    assert "data-live-status" in client.get("/").text
    assert not live("/events/ufc-2-middle-card") and not live("/scoreboard")
    assert not live("/fighters/ali-alpha") and not live("/methodology")
    script = client.get("/static/site.js").text
    assert "data-live" in script and "visibilityState" in script


def write_note(conn, key, kind, text, *, source="model", move=None, when=(2026, 12, 6, 9)):
    """Store a note for a bout the way a pass would, from the bout's real facts."""
    from agentpredict.analysis import basis, notes

    now = datetime(*when, tzinfo=UTC)
    fight_id = load.resolve(conn, "fight", "src", key)
    model = {"model_tag": "fake:1", "seed": 7} if source == "model" else {}
    with conn:
        notes.store(conn, fight_id=fight_id, kind=kind, text=text, source=source,
                    basis=basis.build(conn, fight_id, now=now, move=move), prompt_version="1",
                    check={"passed": True}, now=now, **model)


def test_bout_page_shows_the_notes_with_their_label_and_evidence(client, conn):
    bout = "/events/ufc-3-next-card/ali-alpha-vs-cyril-charlie"
    assert "AI analysis" not in client.get(bout).text                    # nothing written yet
    assert "Latest analysis" not in client.get("/").text

    freeze(conn, "f4", "model/v1", 0.81, 2026, 12, 5, 15)
    start = int(datetime(2026, 12, 4, tzinfo=UTC).timestamp())
    with conn:
        conn.executemany("INSERT INTO market_price_history (market_id, t, price0) VALUES (1, ?, ?)",
                         [(start + i * 3600, 0.30) for i in range(3)])
    write_note(conn, "f4", "preview", "Ali Alpha is favoured. <script>alert(1)</script> A second sentence.")
    page = client.get(bout).text
    assert '<h2 id="ai">AI analysis</h2>' in page and "<h3>Preview " in page
    assert page.index('id="trend"') < page.index('id="ai"') < page.index('id="tape"')
    assert "Ali Alpha is favoured. &lt;script&gt;alert(1)&lt;/script&gt;" in page
    assert "<script>alert(1)</script>" not in page                       # never marked safe
    assert ("Written by AI from the numbers on this page as of Dec 6, 09:00 UTC. "
            "It explains the prediction and never changes it") in page
    assert "<h4>The facts behind it</h4>" in page
    assert "<li>In-House AI Model (v1): Ali Alpha 81%, Cyríl Charlie 19% (locked in Dec 5, 15:00 UTC).</li>" in page
    assert "<li>Polymarket: Ali Alpha 70%, Cyríl Charlie 30% as of Dec 6, 05:00 UTC.</li>" in page
    assert "<li>Gap: the model is 11 points higher on Ali Alpha than the market.</li>" in page
    assert 4 <= page.count("<li>", page.index('id="ai"'), page.index("Tale of the tape")) <= 6
    assert "'unsafe-inline'" not in client.get(bout).headers["content-security-policy"]


def test_a_template_note_says_so_and_a_move_note_comes_first(client, conn):
    from agentpredict.analysis.basis import Move
    from agentpredict.markets.history import PricePoint

    bout = "/events/ufc-3-next-card/ali-alpha-vs-cyril-charlie"
    freeze(conn, "f4", "model/v1", 0.81, 2026, 12, 5, 15)
    write_note(conn, "f4", "preview", "An older preview.", when=(2026, 12, 6, 7))
    write_note(conn, "f4", "preview", "The preview that stands.", source="template")
    move = Move(PricePoint(datetime(2026, 12, 5, 10, tzinfo=UTC), 0.64),
                PricePoint(datetime(2026, 12, 6, 9, 50, tzinfo=UTC), 0.70))
    write_note(conn, "f4", "move", "The price moved. We do not know why.", move=move,
               when=(2026, 12, 6, 10))
    page = client.get(bout).text
    assert page.index("<h3>Price move ") < page.index("<h3>Preview ")
    assert "The preview that stands." in page and "An older preview." not in page
    assert "Written automatically from the numbers on this page" in page
    assert ("<li>Polymarket, Ali Alpha to win: 64% to 70%, 6 points in 24 hours "
            "(Dec 5, 10:00 UTC to Dec 6, 09:50 UTC).</li>") in page
    assert "<li>Why it moved: nothing in our data explains it.</li>" in page

    conn.execute("UPDATE fights SET status = 'cancelled' WHERE fight_id = ?",
                 (load.resolve(conn, "fight", "src", "f4"),))
    conn.commit()
    assert "AI analysis" not in client.get(bout).text                    # a bout that is off has no preview


def test_home_lists_the_latest_notes_with_their_opening(client, conn):
    freeze(conn, "f4", "model/v1", 0.81, 2026, 12, 5, 15)
    freeze(conn, "f5", "model/v1", 0.4, 2026, 12, 5, 15)
    write_note(conn, "f4", "preview", "Ali Alpha vs. Cyríl Charlie is close at 3.5 to 1. Age leans one way. More follows here.")
    write_note(conn, "f5", "preview", "Bob <b>Bravo</b> meets Dan Delta. It is even. And more.", source="template",
               when=(2026, 12, 6, 11))
    home = client.get("/").text
    assert '<h2 id="notes">Latest analysis</h2>' in home
    second = home.index('href="/events/ufc-3-next-card/bob-bravo-vs-dan-delta#ai">Bob Bravo vs. Dan Delta</a>')
    assert home.index('href="/events/ufc-3-next-card/ali-alpha-vs-cyril-charlie#ai"') < second   # card order
    assert "Preview · Dec 6, 11:00 UTC" in home
    assert '<div class="first">Bob &lt;b&gt;Bravo&lt;/b&gt; meets Dan Delta. It is even.</div>' in home
    assert '<div class="first">Ali Alpha vs. Cyríl Charlie is close at 3.5 to 1. Age leans one way.</div>' in home
    assert "More follows here." not in home and "And more." not in home
    assert 'id="analysis"' in client.get("/methodology").text


def test_note_styles_use_no_colour_of_their_own():
    from pathlib import Path

    from agentpredict import web

    css = (Path(web.__file__).parent / "static" / "site.css").read_text()
    rules = css[css.index("/* written notes */"):css.index("/* tiles */")]
    assert "#" not in rules and "rgb" not in rules                      # only the shared variables
    for template in ("bout.html", "home.html"):
        assert "style=" not in (Path(web.__file__).parent / "templates" / template).read_text()
