from datetime import date

import pytest

import fightcanon_files as files
from agentpredict.ingest import fightcanon

ADA, BEN = (501, "Ada Quill"), (502, "Ben Harrow")


def card(*fights):
    return fightcanon.parse_event(files.event(9001, "UFC Fight Night: Quill vs. Harrow",
                                              "2026-12-05", list(fights)))


def test_urls_name_the_promotion_in_hex_and_the_ids_plainly():
    assert fightcanon.event_list_url() == "https://db.fightcanon.com/v1/events/p/554643.json"
    assert fightcanon.event_url("61988") == "https://db.fightcanon.com/v1/e/61988.json"
    assert fightcanon.fighter_url("7") == "https://db.fightcanon.com/v1/f/7.json"
    assert fightcanon.search_url("va") == "https://db.fightcanon.com/v1/sf/7661.json"
    assert fightcanon.meta_url() == "https://db.fightcanon.com/v1/meta.json"


def test_names_are_searched_by_word_without_accents_or_case():
    assert fightcanon.name_words("Íris Conceição-Lund Jr.") == {"iris", "conceicao", "lund", "jr"}
    assert fightcanon.name_words(None) == frozenset()


@pytest.mark.parametrize("word, prefix", [
    ("li", "li"),               # nothing split: the two-letter file has everyone
    ("alvarez", "alv"),         # 'al' is split, 'alv' is not
    ("alexa", "alexa"),
    ("alex", None),             # the word is itself a split prefix: its file is cut short
    ("x", None),
])
def test_the_search_file_for_a_word_is_the_deepest_one_that_is_complete(word, prefix):
    assert fightcanon.search_prefix(word, frozenset({"al", "ale", "alex"})) == prefix


def test_search_files_give_candidates_and_a_split_one_is_refused():
    hits = fightcanon.parse_search(files.search((701, "Noor V. Vantongeren", "noor v vantongeren")))
    assert [(h.key, h.name, sorted(h.words), h.fights) for h in hits] == [
        ("701", "Noor V. Vantongeren", ["noor", "v", "vantongeren"], 9)]
    with pytest.raises(fightcanon.FormatError):
        fightcanon.parse_search(files.search((701, "Noor Vantongeren", "noor vantongeren"), split=True))
    assert fightcanon.parse_search_splits(files.meta("al", "ale")) == {"al", "ale"}
    with pytest.raises(fightcanon.FormatError):
        fightcanon.parse_search_splits("{}")


def test_fighter_file_gives_the_date_of_the_last_bout_anywhere():
    file = fightcanon.parse_fighter(files.fighter(7, "Ada Quill", fought=("2026-09-01", "2025-02-14")))
    assert file.last_fight == date(2026, 9, 1)
    assert fightcanon.parse_fighter(files.fighter(7, "Ada Quill")).last_fight is None
    assert fightcanon.parse_fighter(files.fighter(7, "Ada Quill", fought=("2019", None))).last_fight is None


def test_event_list_rows_become_dated_events():
    listed = fightcanon.parse_event_list(files.event_list(
        (9001, "UFC Fight Night: Quill vs. Harrow", "2026-12-05", 9),
        (8990, "UFC 334", "2026-11-14", 13)))
    assert listed[0] == fightcanon.ListedEvent("9001", "UFC Fight Night: Quill vs. Harrow",
                                               date(2026, 12, 5), 9)
    assert [e.key for e in listed] == ["9001", "8990"]


def test_a_decided_bout_is_read_with_its_result_and_every_round():
    parsed = card(files.fight(7001, ADA, BEN, result=("L", "W"), method="Decision - Split"))
    assert (parsed.key, parsed.event_date, parsed.location) == (
        "9001", date(2026, 12, 5), "Lisbon, Portugal")
    bout = parsed.bouts[0]
    assert (bout.key, bout.fighter_a_key, bout.fighter_b_name) == ("7001", "501", "Ben Harrow")
    assert (bout.outcome, bout.method, bout.end_round, bout.end_time_s) == ("b", "S-DEC", 3, 300)
    assert (bout.bout_label, bout.time_format, bout.referee) == (
        "Lightweight Bout", "3 Rnd (5-5-5)", "Rhea Okafor")
    assert bout.problems == ()
    assert len(bout.round_stats) == 6
    first = bout.round_stats[0]
    assert (first.fighter_key, first.round, first.sig_landed, first.sig_attempted) == ("501", 1, 11, 23)
    assert (first.control_s, first.ground_landed, first.ground_attempted) == (45, 1, 2)


@pytest.mark.parametrize("result, outcome", [(("W", "L"), "a"), (("D", "D"), "draw"),
                                             (("NC", "NC"), "nc")])
def test_results_map_to_outcomes(result, outcome):
    assert card(files.fight(7001, ADA, BEN, result=result)).bouts[0].outcome == outcome


def test_statistics_caught_mid_count_are_not_used():
    bout = card(files.fight(7001, ADA, BEN, stat_rounds=2)).bouts[0]
    assert bout.round_stats == ()
    assert bout.outcome == "a"                                # the result is still read
    assert "rounds [1, 2] of a bout that ended in round 3" in bout.problems[0]


def test_only_the_official_crew_is_taken():
    bout = card(files.fight(7001, ADA, BEN, crew="sofascore")).bouts[0]
    assert bout.round_stats == () and bout.problems == ()


def test_a_missing_count_rejects_the_bout_statistics_but_control_time_may_be_absent():
    row, entry = files.fight(7001, ADA, BEN, end_round=1, end_time="2:10", method="KO/TKO")
    at = files.STAT_COLS.index
    entry[0]["rows"][0][at("ctrl_sec")] = None
    bout = card((row, entry)).bouts[0]
    assert bout.round_stats[0].control_s is None

    entry[0]["rows"][1][at("td_att")] = None
    bout = card((row, entry)).bouts[0]
    assert bout.round_stats == ()
    assert "lacks td_attempted" in bout.problems[0]


def test_statistics_for_a_stranger_are_rejected():
    row, entry = files.fight(7001, ADA, BEN, end_round=1)
    entry[0]["rows"][0][0] = 999
    assert "who is not in the bout" in card((row, entry)).bouts[0].problems[0]


def test_an_unknown_method_is_reported_not_fatal():
    bout = card(files.fight(7001, ADA, BEN, method="No Contest (Premature Stoppage)",
                            result=("NC", "NC"))).bouts[0]
    assert bout.method is None and bout.outcome == "nc"
    assert "unknown method" in bout.problems[0]


def test_fighter_file_gives_measurements_and_other_ids():
    file = fightcanon.parse_fighter(files.fighter(501, "Ada Quill", ufcstats="0123456789abcdef"))
    rec = file.record
    assert (rec.source, rec.key, rec.name) == ("fightcanon", "501", "Ada Quill")
    assert (rec.date_of_birth, rec.height_in, rec.reach_in, rec.stance) == (
        date(1994, 3, 2), 70.0, 72.5, "Southpaw")
    assert file.aliases == {"ufcstats": ("0123456789abcdef",)}

    sparse = fightcanon.parse_fighter(files.fighter(502, "Ben Harrow", dob=None, reach=None,
                                                    stance="Unheard-of"))
    assert (sparse.record.date_of_birth, sparse.record.reach_in, sparse.record.stance) == (
        None, None, None)


@pytest.mark.parametrize("text", ["<html>challenge</html>", "[]", '{"event": {}}',
                                  '{"event": {"event_id": 1, "name": "x", "date": "2026-12-05"}}'])
def test_documents_of_another_shape_raise_format_error(text):
    with pytest.raises(fightcanon.FormatError):
        fightcanon.parse_event(text)
