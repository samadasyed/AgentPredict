from datetime import date
from pathlib import Path

import pytest

from agentpredict.ingest import wikipedia as w

FIXTURES = Path(__file__).parent / "fixtures" / "wikipedia"


def read(name: str) -> str:
    return (FIXTURES / name).read_text(encoding="utf-8")


def test_event_list_returns_scheduled_events_with_pages():
    events = w.parse_event_list(read("event_list.html"))
    by_title = {e.title: e for e in events}
    ufc335 = by_title["UFC 335: Oliveira vs. Lopes"]
    assert (ufc335.page, ufc335.event_date) == ("UFC_335", date(2026, 12, 12))
    assert by_title["UFC Fight Night 301"].page is None       # announced but no article yet
    assert all(e.event_date >= date(2026, 12, 12) for e in events)   # past events excluded
    assert len(events) == 9


def test_scheduled_card():
    card = w.parse_event_page(read("event_scheduled.html"))
    assert (card.title, card.event_date) == ("UFC 335: Oliveira vs. Lopes", date(2026, 12, 12))
    assert card.venue == "T-Mobile Arena"
    assert card.city == "Paradise, Nevada, United States"
    assert not card.has_results
    assert len(card.bouts) == 10
    main = card.bouts[0]
    assert (main.position, main.segment, main.weight_class) == (1, "Main card", "Lightweight")
    assert (main.fighter_a, main.fighter_b) == ("Charles Oliveira", "Diego Lopes")
    assert (main.fighter_a_page, main.fighter_b_page) == ("Charles_Oliveira", "Diego_Lopes_(fighter)")
    assert main.is_title_fight and not main.is_interim_title
    assert main.outcome is None and main.method is None
    last = card.bouts[-1]
    assert (last.segment, last.fighter_a, last.fighter_a_page) == (
        "Early preliminary card", "Roque Conceição Jr.", None)
    assert [b.position for b in card.bouts] == list(range(1, 11))
    assert sum(b.is_title_fight for b in card.bouts) == 1
    assert card.bouts[7].weight_class == "Women's Bantamweight"


def test_completed_card_results():
    card = w.parse_event_page(read("event_completed.html"))
    assert card.event_date == date(2026, 12, 5) and card.has_results
    assert len(card.bouts) == 14
    main = card.bouts[0]
    assert (main.fighter_a, main.fighter_b, main.outcome) == ("Roman Kopylov", "Israel Adesanya", "a")
    assert (main.method, main.end_round, main.end_time_s) == ("U-DEC", 5, 300)
    assert main.method_detail == "unanimous; 49–46, 48–47, 48–47"
    by_winner = {b.fighter_a: b for b in card.bouts}
    assert (by_winner["Ian Machado Garry"].method, by_winner["Ian Machado Garry"].end_round,
            by_winner["Ian Machado Garry"].end_time_s) == ("KO/TKO", 4, 228)
    assert by_winner["Mairon Santos"].method == "KO/TKO"
    assert by_winner["Jafel Filho"].method == "SUB"
    assert by_winner["Levan Chokheli"].method == "S-DEC"
    assert by_winner["Magomed Tuchalov"].fighter_b == "Ion Cuțelaba"
    assert all(b.outcome == "a" for b in card.bouts)


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("Decision (unanimous) (30–27, 30–27, 29–28)", (None, "U-DEC")),
        ("Decision (majority) (29–28, 28–28, 29–28)", (None, "M-DEC")),
        ("Technical Decision (split) (29–28, 28–29, 29–28)", (None, "S-DEC")),
        ("TKO (punches)", (None, "KO/TKO")),
        ("KO (head kick)[12]", (None, "KO/TKO")),
        ("TKO (doctor stoppage)", (None, "DOC")),
        ("Submission (rear-naked choke)", (None, "SUB")),
        ("Technical Submission (guillotine choke)", (None, "SUB")),
        ("DQ (illegal knee)", (None, "DQ")),
        ("Draw (majority) (28–28, 28–28, 29–27)", ("draw", "M-DEC")),
        ("No contest (accidental eye poke)", ("nc", None)),
    ],
)
def test_method_parsing(raw, expected):
    assert w._method(raw)[:2] == expected


def test_unknown_method_and_malformed_pages_fail_loudly():
    with pytest.raises(w.ParseError):
        w._method("Forfeit")
    with pytest.raises(w.ParseError):
        w.parse_event_page("<html><body><h1>x</h1></body></html>")
    announced = ('<table class="infobox"><tr><th colspan="2">UFC 400</th></tr>'
                 '<tr><th>Date</th><td>July 1, 2028 (<span>2028-07-01</span>)</td></tr></table>')
    card = w.parse_event_page(announced)                 # announced, no bouts yet: not an error
    assert (card.title, card.bouts) == ("UFC 400", ())
    with pytest.raises(w.ParseError):
        w.parse_event_list("<html><body><table><tr><th>#</th></tr></table></body></html>")
