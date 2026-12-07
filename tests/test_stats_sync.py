from datetime import UTC, date, datetime, timedelta

import httpx
import pytest

import fightcanon_files as files
from agentpredict import db
from agentpredict.fetch import Fetcher
from agentpredict.ingest import fightcanon, load
from agentpredict.ingest import stats_sync as sync
from agentpredict.ingest.records import EventRecord, FighterRecord, FightRecord
from agentpredict.rawstore import RawStore

TODAY = date(2026, 12, 6)
CARD_DATE = date(2026, 12, 5)
EVENT = "UFC Fight Night: Quill vs. Harrow"

# Source ids and the names the source uses; ours differ where a test needs them to.
ADA, BEN = (501, "Ada Quill"), (502, "Ben Harrow")
CAL, DOV = (503, "Calum Letho-Voss"), (504, "Dov Marrin")


@pytest.fixture
def conn(tmp_path):
    conn = db.connect(tmp_path / "t.sqlite")
    db.migrate(conn)
    return conn


def hold_card(conn, bouts, *, on=CARD_DATE, name=EVENT, source="wikipedia"):
    """Put a decided card of ours in the database, the way the schedule sync would."""
    with conn:
        load.upsert_event(conn, EventRecord(source, name, name, on))
        for a, b in bouts:
            for fighter in (a, b):
                load.upsert_fighter(conn, FighterRecord(source, fighter, fighter))
            load.upsert_fight(conn, FightRecord(
                source, f"{a}|{b}", name, a, b, outcome="a", method="U-DEC", end_round=3,
                end_time_s=300, bout_label="Lightweight", time_format="3 Rnd (5-5-5)"))
    return conn.execute("SELECT event_id FROM events WHERE name = ?", (name,)).fetchone()[0]


def fight_id(conn, a_name):
    return conn.execute(
        """SELECT fight_id FROM fights f JOIN fighters a ON a.fighter_id = f.fighter_a_id
           JOIN fighters b ON b.fighter_id = f.fighter_b_id WHERE ? IN (a.name, b.name)""",
        (a_name,)).fetchone()[0]


def stat_rows(conn, fight):
    return conn.execute("SELECT count(*) FROM fight_round_stats WHERE fight_id = ?",
                        (fight,)).fetchone()[0]


def apply(conn, event_id, text):
    report = sync.StatsReport()
    with conn:
        sync.apply_card(conn, event_id, fightcanon.parse_event(text), report=report)
    return report


def one_card(*fights, on="2026-12-05"):
    return files.event(9001, EVENT, on, list(fights))


# ── one card ─────────────────────────────────────────────────────────────────


def test_statistics_land_on_our_bout_whichever_way_round_the_source_lists_it(conn):
    event_id = hold_card(conn, [("Ada Quill", "Ben Harrow")])
    # The source lists the loser first.
    report = apply(conn, event_id, one_card(files.fight(7001, BEN, ADA, result=("L", "W"))))

    fight = fight_id(conn, "Ada Quill")
    assert stat_rows(conn, fight) == 6
    assert (report.bouts_given_stats, report.fighters_linked) == (1, 2)
    assert report.unplaced == report.loose_matches == report.warnings == []
    row = conn.execute("SELECT outcome, referee FROM fights WHERE fight_id = ?", (fight,)).fetchone()
    assert tuple(row) == ("a", "Rhea Okafor")           # our order kept; the gap filled
    ada = load.resolve(conn, "fighter", "fightcanon", "501")
    landed = conn.execute(
        "SELECT sig_landed FROM fight_round_stats WHERE fight_id = ? AND fighter_id = ? AND round = 1",
        (fight, ada)).fetchone()[0]
    assert landed == 12                                  # second-listed fighter's row, not the first's
    assert conn.execute("SELECT count(*) FROM data_discrepancies").fetchone()[0] == 0
    assert tuple(conn.execute("SELECT source FROM fight_stat_sources WHERE fight_id = ?",
                              (fight,)).fetchone()) == ("fightcanon",)


def test_applying_the_same_card_twice_changes_nothing(conn):
    event_id = hold_card(conn, [("Ada Quill", "Ben Harrow")])
    text = one_card(files.fight(7001, ADA, BEN))
    apply(conn, event_id, text)
    before = conn.total_changes
    report = apply(conn, event_id, text)
    assert conn.total_changes == before
    assert (report.bouts_given_stats, report.bouts_corrected, report.fighters_linked) == (0, 0, 0)


def test_a_later_correction_replaces_the_statistics_and_is_counted(conn):
    event_id = hold_card(conn, [("Ada Quill", "Ben Harrow")])
    row, entry = files.fight(7001, ADA, BEN)
    apply(conn, event_id, one_card((row, entry)))
    entry[0]["rows"][0][files.STAT_COLS.index("knockdowns")] = 1
    report = apply(conn, event_id, one_card((row, entry)))
    assert (report.bouts_given_stats, report.bouts_corrected) == (0, 1)
    assert conn.execute("SELECT sum(knockdowns) FROM fight_round_stats").fetchone()[0] == 1


def test_a_different_spelling_is_matched_within_the_card_and_reported(conn):
    event_id = hold_card(conn, [("Calum Voss", "Dov Marrin"), ("Ada Quill", "Ben Harrow")])
    report = apply(conn, event_id, one_card(files.fight(7002, CAL, DOV)))
    assert report.loose_matches == ["Calum Letho-Voss → Calum Voss (subset)"]
    assert stat_rows(conn, fight_id(conn, "Calum Voss")) == 6
    link = conn.execute("SELECT matched_by FROM fighter_xref WHERE source = 'fightcanon' "
                        "AND source_key = '503'").fetchone()
    assert link[0] == "subset"


def test_a_bout_we_do_not_hold_is_reported_and_creates_nothing(conn):
    event_id = hold_card(conn, [("Ada Quill", "Ben Harrow")])
    counts = [conn.execute(f"SELECT count(*) FROM {t}").fetchone()[0] for t in ("fights", "fighters")]
    report = apply(conn, event_id, one_card(files.fight(7003, CAL, DOV)))
    assert report.unplaced == [f"{EVENT}: Calum Letho-Voss vs Dov Marrin"]
    assert counts == [conn.execute(f"SELECT count(*) FROM {t}").fetchone()[0]
                      for t in ("fights", "fighters")]


def test_a_known_fighter_cannot_be_placed_in_someone_elses_bout(conn):
    event_id = hold_card(conn, [("Ada Quill", "Ben Harrow"), ("Calum Voss", "Dov Marrin")])
    apply(conn, event_id, one_card(files.fight(7001, ADA, BEN)))
    # The source now claims fighter 501 (already linked to Ada) fought Dov Marrin.
    report = apply(conn, event_id, one_card(files.fight(7009, (501, "Calum Voss"), DOV)))
    assert report.unplaced == [f"{EVENT}: Calum Voss vs Dov Marrin"]
    assert stat_rows(conn, fight_id(conn, "Dov Marrin")) == 0


def test_a_disagreement_about_the_winner_is_queued_not_applied(conn):
    event_id = hold_card(conn, [("Ada Quill", "Ben Harrow")])
    apply(conn, event_id, one_card(files.fight(7001, ADA, BEN, result=("L", "W"))))
    fight = fight_id(conn, "Ada Quill")
    assert conn.execute("SELECT outcome FROM fights WHERE fight_id = ?", (fight,)).fetchone()[0] == "a"
    queued = conn.execute("SELECT field, held_value, other_source, other_value "
                          "FROM data_discrepancies").fetchall()
    assert [tuple(r) for r in queued] == [("outcome", "a", "fightcanon", "b")]


def test_half_counted_statistics_are_left_out_and_explained(conn):
    event_id = hold_card(conn, [("Ada Quill", "Ben Harrow")])
    report = apply(conn, event_id, one_card(files.fight(7001, ADA, BEN, stat_rounds=2)))
    assert stat_rows(conn, fight_id(conn, "Ada Quill")) == 0
    assert report.bouts_given_stats == 0
    assert "statistics not used" in report.warnings[0]


def test_a_card_already_linked_to_another_event_is_skipped(conn):
    first = hold_card(conn, [("Ada Quill", "Ben Harrow")])
    other = hold_card(conn, [("Calum Voss", "Dov Marrin")], on=date(2026, 11, 28), name="UFC 900")
    apply(conn, first, one_card(files.fight(7001, ADA, BEN)))
    report = apply(conn, other, one_card(files.fight(7002, CAL, DOV)))
    assert "already linked to a different event" in report.warnings[0]
    assert stat_rows(conn, fight_id(conn, "Dov Marrin")) == 0


# ── the pass ─────────────────────────────────────────────────────────────────


class Mirror:
    """A fake of the source: path → body, and a log of what was requested."""

    def __init__(self, tmp_path, conn, now=datetime(2026, 12, 6, 12, tzinfo=UTC)):
        self.files: dict[str, str] = {}
        self.requested: list[str] = []
        self.now = now

        def handler(request: httpx.Request) -> httpx.Response:
            self.requested.append(request.url.path)
            if request.url.path == "/robots.txt":
                return httpx.Response(404)
            body = self.files.get(request.url.path)
            return httpx.Response(200, text=body) if body else httpx.Response(404)

        self.fetcher = Fetcher(
            conn, RawStore(tmp_path / "raw"), user_agent="TestBot/1.0",
            client=httpx.Client(transport=httpx.MockTransport(handler)),
            sleep=lambda s: None, now=lambda: self.now)

    def publish(self, *, listed=None, cards=(), fighters=(), meta=None, searches=()):
        if meta is not None:
            self.files["/v1/meta.json"] = meta
        for prefix, text in searches:
            self.files[f"/v1/sf/{prefix.encode().hex()}.json"] = text
        if listed is not None:
            self.files["/v1/events/p/554643.json"] = files.event_list(*listed)
        for key, text in cards:
            self.files[f"/v1/e/{key}.json"] = text
        for key, text in fighters:
            self.files[f"/v1/f/{key}.json"] = text

    def fetched(self):
        seen = [p for p in self.requested if p != "/robots.txt"]
        self.requested.clear()
        return seen


def test_nothing_recent_means_no_requests(tmp_path, conn):
    hold_card(conn, [("Ada Quill", "Ben Harrow")], on=date(2024, 5, 4))
    mirror = Mirror(tmp_path, conn)
    report = sync.sync_stats(conn, mirror.fetcher, today=TODAY)
    assert report.cards_checked == 0 and mirror.requested == []


def test_a_pass_finds_the_card_by_date_fills_statistics_and_measurements(tmp_path, conn):
    hold_card(conn, [("Ada Quill", "Ben Harrow"), ("Calum Voss", "Dov Marrin")])
    mirror = Mirror(tmp_path, conn)
    mirror.publish(
        listed=[(9001, EVENT, "2026-12-05", 1), (8990, "UFC 334", "2026-11-14", 13)],
        cards=[("9001", one_card(files.fight(7001, ADA, BEN)))],
        fighters=[("501", files.fighter(501, "Ada Quill", ufcstats="aaaaaaaaaaaaaaaa")),
                  ("502", files.fighter(502, "Ben Harrow", reach=None))])

    report = sync.sync_stats(conn, mirror.fetcher, today=TODAY)

    assert mirror.fetched() == ["/v1/events/p/554643.json", "/v1/e/9001.json",
                                "/v1/f/501.json", "/v1/f/502.json"]
    assert (report.cards_checked, report.bouts_given_stats, report.measurements_filled) == (1, 1, 2)
    assert report.waiting == [f"{EVENT}: Calum Voss vs Dov Marrin"]      # not in the source yet
    ada = conn.execute("SELECT fighter_id, date_of_birth, reach_in, stance FROM fighters "
                       "WHERE name = 'Ada Quill'").fetchone()
    assert tuple(ada)[1:] == ("1994-03-02", 72.5, "Southpaw")
    assert load.resolve(conn, "fighter", "ufcstats", "aaaaaaaaaaaaaaaa") == ada["fighter_id"]
    doc = conn.execute("SELECT d.url FROM fight_stat_sources s JOIN raw_documents d "
                       "ON d.doc_id = s.source_doc_id").fetchone()
    assert doc[0].endswith("/v1/e/9001.json")                            # provenance kept

    # Within the reuse window nothing is asked again, and nothing changes.
    before = conn.total_changes
    again = sync.sync_stats(conn, mirror.fetcher, today=TODAY)
    assert mirror.fetched() == []
    assert again.bouts_given_stats == 0 and conn.total_changes == before


def test_the_rest_of_the_card_arrives_on_a_later_pass(tmp_path, conn):
    hold_card(conn, [("Ada Quill", "Ben Harrow"), ("Calum Voss", "Dov Marrin")])
    mirror = Mirror(tmp_path, conn)
    mirror.publish(listed=[(9001, EVENT, "2026-12-05", 1)],
                   cards=[("9001", one_card(files.fight(7001, ADA, BEN)))])
    sync.sync_stats(conn, mirror.fetcher, today=TODAY)
    mirror.fetched()

    mirror.publish(cards=[("9001", one_card(files.fight(7001, ADA, BEN),
                                            files.fight(7002, CAL, DOV)))])
    mirror.now += timedelta(hours=4)
    report = sync.sync_stats(conn, mirror.fetcher, today=TODAY)

    assert mirror.fetched()[0] == "/v1/e/9001.json"       # the card is known: no list needed
    assert (report.bouts_given_stats, report.waiting) == (1, [])
    assert report.loose_matches == ["Calum Letho-Voss → Calum Voss (subset)"]


def test_a_booked_fighter_is_looked_up_through_the_last_card_they_fought_on(tmp_path, conn):
    # An old card with statistics already held, and one of its fighters booked again.
    hold_card(conn, [("Ada Quill", "Ben Harrow")], on=date(2025, 3, 1), name="UFC 800")
    apply_as = files.event(8000, "UFC 800", "2025-03-01", [files.fight(6001, ADA, BEN)])
    with conn:
        load.upsert_event(conn, EventRecord("wikipedia", "next", "UFC 901", date(2026, 12, 12),
                                            status="scheduled"))
        load.upsert_fighter(conn, FighterRecord("wikipedia", "Newcomer", "Newcomer"))
        load.upsert_fight(conn, FightRecord("wikipedia", "next-1", "next", "Ada Quill", "Newcomer",
                                            status="scheduled"))
    mirror = Mirror(tmp_path, conn)
    mirror.publish(listed=[(8000, "UFC 800", "2025-03-01", 1)], cards=[("8000", apply_as)],
                   fighters=[("501", files.fighter(501, "Ada Quill")),
                             ("502", files.fighter(502, "Ben Harrow"))])

    report = sync.sync_stats(conn, mirror.fetcher, today=TODAY)

    assert mirror.fetched() == ["/v1/events/p/554643.json", "/v1/e/8000.json",
                                "/v1/f/501.json", "/v1/f/502.json"]
    assert report.measurements_filled == 2               # everyone on a card that was read
    assert report.bouts_given_stats == 1
    assert conn.execute("SELECT reach_in FROM fighters WHERE name = 'Ada Quill'").fetchone()[0] == 72.5

    # Ada is now known to the source, so the old card is not a target again.
    mirror.now += timedelta(days=2)
    sync.sync_stats(conn, mirror.fetcher, today=TODAY)
    assert "/v1/e/8000.json" not in mirror.fetched()


def test_a_source_card_dated_a_day_off_still_matches(tmp_path, conn):
    hold_card(conn, [("Ada Quill", "Ben Harrow")])
    mirror = Mirror(tmp_path, conn)
    mirror.publish(listed=[(9001, EVENT, "2026-12-06", 1)],
                   cards=[("9001", one_card(files.fight(7001, ADA, BEN), on="2026-12-06"))])
    assert sync.sync_stats(conn, mirror.fetcher, today=TODAY).bouts_given_stats == 1


def test_an_unreachable_source_is_a_warning_not_a_crash(tmp_path, conn):
    hold_card(conn, [("Ada Quill", "Ben Harrow")])
    mirror = Mirror(tmp_path, conn)                      # publishes nothing: every file is a 404
    report = sync.sync_stats(conn, mirror.fetcher, today=TODAY)
    assert report.cards_checked == 0
    assert "event list not read" in report.warnings[0]
    assert report.waiting == [f"{EVENT}: Ada Quill vs Ben Harrow"]


def test_a_page_that_is_not_the_expected_json_is_a_warning(tmp_path, conn):
    hold_card(conn, [("Ada Quill", "Ben Harrow")])
    mirror = Mirror(tmp_path, conn)
    mirror.publish(listed=[(9001, EVENT, "2026-12-05", 1)])
    mirror.files["/v1/e/9001.json"] = "<html>Checking your browser…</html>"
    report = sync.sync_stats(conn, mirror.fetcher, today=TODAY)
    assert "card not read" in report.warnings[0]


def test_a_name_link_that_contradicts_the_historical_id_is_flagged(tmp_path, conn):
    # Our history holds someone else under the id the source gives for its "Ada Quill".
    with conn:
        other = load.upsert_fighter(conn, FighterRecord("ufcstats", "bbbbbbbbbbbbbbbb", "Zed Other"))
    hold_card(conn, [("Ada Quill", "Ben Harrow")])
    mirror = Mirror(tmp_path, conn)
    mirror.publish(listed=[(9001, EVENT, "2026-12-05", 1)],
                   cards=[("9001", one_card(files.fight(7001, ADA, BEN)))],
                   fighters=[("501", files.fighter(501, "Ada Quill", ufcstats="bbbbbbbbbbbbbbbb")),
                             ("502", files.fighter(502, "Ben Harrow"))])
    report = sync.sync_stats(conn, mirror.fetcher, today=TODAY)
    assert any("identity conflict" in w and f"our fighter {other}" in w for w in report.warnings)
    assert load.resolve(conn, "fighter", "ufcstats", "bbbbbbbbbbbbbbbb") == other   # left alone


# ── newcomers ────────────────────────────────────────────────────────────────

NOOR = "Noor Vantongeren Jr."
NOOR_HIT = (701, "Noor V. Vantongeren", "noor v vantongeren")


def book(conn, a, b, *, on=date(2026, 12, 12), event="UFC 901"):
    with conn:
        load.upsert_event(conn, EventRecord("wikipedia", event, event, on, status="scheduled"))
        for name in (a, b):
            load.upsert_fighter(conn, FighterRecord("wikipedia", name, name))
        load.upsert_fight(conn, FightRecord("wikipedia", f"{a}|{b}", event, a, b, status="scheduled"))


def fighter_row(conn, name):
    return conn.execute("SELECT fighter_id, name, date_of_birth, height_in, reach_in, stance "
                        "FROM fighters WHERE name = ?", (name,)).fetchone()


def test_a_booked_newcomer_is_found_by_name_and_measured(tmp_path, conn):
    book(conn, NOOR, "Opponent")
    mirror = Mirror(tmp_path, conn)
    mirror.publish(
        meta=files.meta("va"),                           # 'va' is split, so the 'van' file is read
        searches=[("van", files.search(NOOR_HIT, (702, "Ilse Vandermolen", "ilse vandermolen")))],
        fighters=[("701", files.fighter(701, "Noor V. Vantongeren", ufcstats="cccccccccccccccc",
                                        fought=("2026-09-01",)))])

    report = sync.sync_stats(conn, mirror.fetcher, today=TODAY)

    assert mirror.fetched() == ["/v1/meta.json", "/v1/sf/76616e.json", "/v1/f/701.json"]
    assert (report.newcomers_found, report.fighters_linked, report.measurements_filled) == (1, 1, 1)
    assert report.loose_matches == [f"Noor V. Vantongeren → {NOOR} (name search)"]
    assert report.newcomers_waiting == ["Opponent: one word is not enough to search on"]
    noor = fighter_row(conn, NOOR)                       # our spelling of the name is kept
    assert tuple(noor)[2:] == ("1994-03-02", 70, 72.5, "Southpaw")
    assert tuple(conn.execute("SELECT fighter_id, matched_by FROM fighter_xref WHERE source = 'fightcanon' "
                              "AND source_key = '701'").fetchone()) == (noor["fighter_id"], "name_search")
    assert load.resolve(conn, "fighter", "ufcstats", "cccccccccccccccc") == noor["fighter_id"]

    before = conn.total_changes
    sync.sync_stats(conn, mirror.fetcher, today=TODAY)
    assert mirror.fetched() == [] and conn.total_changes == before


def someone_else(conn, source, key):
    with conn:
        return load.upsert_fighter(conn, FighterRecord(source, key, "Somebody Else"), match_existing=False)


@pytest.mark.parametrize("hits, file, setup, why", [
    ([], None, None, "not in the source"),
    ([NOOR_HIT, (703, "Noor Vantongeren", "noor vantongeren")], None, None,
     "2 fighters in the source carry that name"),
    ([NOOR_HIT], {"fought": ("2026-09-01",)}, None, "is not known to ufcstats yet"),
    ([NOOR_HIT], {"ufcstats": "cccccccccccccccc", "fought": ("2019-05-04",)}, None,
     "has no bout in the last three years"),
    ([NOOR_HIT], {"ufcstats": "cccccccccccccccc"}, None, "has no bout in the last three years"),
    ([NOOR_HIT], {"ufcstats": "cccccccccccccccc", "fought": ("2026-09-01",)},
     ("ufcstats", "cccccccccccccccc"), "has a ufcstats id that another fighter of ours holds"),
    ([NOOR_HIT], None, ("fightcanon", "701"), "is already linked to another fighter of ours"),
])
def test_a_newcomer_is_not_taken_on_a_name_alone(tmp_path, conn, hits, file, setup, why):
    book(conn, NOOR, "Ben Harrow")
    if setup:
        someone_else(conn, *setup)
    mirror = Mirror(tmp_path, conn)
    mirror.publish(meta=files.meta(), searches=[("va", files.search(*hits)), ("ha", files.search())],
                   fighters=[("701", files.fighter(701, "Noor V. Vantongeren", **file))] if file else ())

    report = sync.sync_stats(conn, mirror.fetcher, today=TODAY)

    assert report.newcomers_found == 0 and report.warnings == []
    assert [line for line in report.newcomers_waiting if line.startswith(NOOR) and why in line]
    noor = fighter_row(conn, NOOR)
    assert tuple(noor)[2:] == (None, None, None, None)
    assert conn.execute("SELECT count(*) FROM fighter_xref WHERE fighter_id = ? AND source <> 'wikipedia'",
                        (noor["fighter_id"],)).fetchone()[0] == 0
    if file is None:
        assert "/v1/f/701.json" not in mirror.fetched()


def test_no_name_search_when_its_index_cannot_be_read(tmp_path, conn):
    book(conn, NOOR, "Ben Harrow")
    mirror = Mirror(tmp_path, conn)                      # publishes nothing
    report = sync.sync_stats(conn, mirror.fetcher, today=TODAY)
    assert mirror.fetched() == ["/v1/meta.json"]
    assert report.newcomers_found == 0 and "name search not read" in report.warnings[0]


def test_cli_prints_the_report(tmp_path, monkeypatch, capsys):
    import json

    from agentpredict import cli

    monkeypatch.setenv("AP_DATA_DIR", str(tmp_path))
    assert cli.main(["sync-stats"]) == 0                 # empty database: nothing to ask about
    assert json.loads(capsys.readouterr().out)["cards_checked"] == 0
