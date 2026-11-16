"""Parsers for English Wikipedia's UFC event pages (CC BY-SA 4.0).

Wikipedia is our source for the *schedule* (announced cards, replacements,
cancellations) and an independent source of *results*. It carries no fight
statistics. Two page shapes are parsed:

* ``List_of_UFC_events`` — the "Scheduled events" table;
* an event page — the infobox (date, venue, city) and the fight-card table,
  whose rows read ``weight class | fighter | vs. | fighter`` before the event
  and ``weight class | winner | def. | loser | method | round | time`` after.

These functions are pure (HTML in, dataclasses out). Network access and
database writes live in :mod:`agentpredict.ingest.schedule_sync`.

Volunteer-edited pages can be wrong or vandalised, so callers treat this as
one source among several: results are cross-checked against the stats source
when it arrives (see ``data_discrepancies``).
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date
from urllib.parse import unquote, urlsplit

from selectolax.lexbor import LexborHTMLParser, LexborNode

from agentpredict import normalize

__all__ = ["ListedEvent", "CardBout", "EventCard", "parse_event_list", "parse_event_page",
           "ParseError"]

SOURCE = "wikipedia"


class ParseError(Exception):
    pass


@dataclass(frozen=True)
class ListedEvent:
    title: str
    page: str | None       # article title, e.g. 'UFC_335'; None when not yet linked
    event_date: date


@dataclass(frozen=True)
class CardBout:
    position: int                # 1 = main event
    segment: str | None          # 'Main card', 'Preliminary card', …
    weight_class: str            # as printed, e.g. "Women's Bantamweight"
    fighter_a: str               # first listed (the winner once a result is posted)
    fighter_a_page: str | None
    fighter_b: str
    fighter_b_page: str | None
    is_title_fight: bool
    is_interim_title: bool
    outcome: str | None = None   # 'a' | 'draw' | 'nc' once decided, else None
    method: str | None = None    # normalised code
    method_detail: str | None = None
    end_round: int | None = None
    end_time_s: int | None = None


@dataclass(frozen=True)
class EventCard:
    title: str
    event_date: date
    venue: str | None
    city: str | None
    bouts: tuple[CardBout, ...]

    @property
    def has_results(self) -> bool:
        return any(b.outcome is not None for b in self.bouts)


def _text(node: LexborNode | None) -> str:
    if node is None:
        return ""
    text = " ".join(node.text(separator=" ", strip=True).split())
    # Linked words arrive as separate nodes, which leaves "Paradise, Nevada , United States".
    return re.sub(r" ([,;])", r"\1", text)


def _page(node: LexborNode | None) -> str | None:
    """Article title a cell links to, or None (red links and anchors do not count)."""
    if node is None:
        return None
    for link in node.css("a"):
        href = link.attributes.get("href") or ""
        path = urlsplit(href).path
        if "/wiki/" in path and "redlink" not in href:
            title = unquote(path.split("/wiki/", 1)[1])
            if ":" not in title or title.startswith("UFC"):
                return title
    return None


def _strip_refs(text: str) -> str:
    return re.sub(r"\s*\[[^\]]*\]", "", text).strip()


# ── events list ──────────────────────────────────────────────────────────────


def parse_event_list(html: str) -> list[ListedEvent]:
    """Scheduled events, soonest last (the page lists the furthest-out first)."""
    tree = LexborHTMLParser(html)
    for table in tree.css("table"):
        rows = table.css("tr")
        if not rows:
            continue
        header = [_text(c) for c in rows[0].css("th")]
        if header[:2] != ["Event", "Date"]:
            continue  # the past-events table starts with '#'
        events = []
        for row in rows[1:]:
            cells = row.css("td")
            if len(cells) < 2:
                continue
            title = _strip_refs(_text(cells[0]))
            try:
                when = normalize.parse_date(_strip_refs(_text(cells[1])))
            except ValueError:
                continue  # "TBA" and similar
            if title and when:
                events.append(ListedEvent(title, _page(cells[0]), when))
        return events
    raise ParseError("no 'Scheduled events' table found (header Event | Date | …)")


# ── event page ───────────────────────────────────────────────────────────────

_CHAMPION = re.compile(r"\((c|ic)\)", re.IGNORECASE)

_DECISIONS = {"unanimous": "U-DEC", "split": "S-DEC", "majority": "M-DEC"}


def _method(raw: str) -> tuple[str | None, str | None, str | None]:
    """'Decision (unanimous) (49–46, …)' → (outcome_override, code, detail)."""
    text = _strip_refs(raw)
    if not text:
        return None, None, None
    lowered = text.lower()
    head = lowered.split("(", 1)[0].strip()
    detail_parts = re.findall(r"\(([^)]*)\)", text)
    detail = "; ".join(detail_parts) or None
    kind = next((code for word, code in _DECISIONS.items() if word in lowered), None)
    if head.startswith("no contest"):
        return "nc", None, detail
    if head.startswith("draw"):
        return "draw", kind, detail
    if "decision" in head:
        if kind is None:
            raise ParseError(f"decision without a recognised type: {raw!r}")
        return None, kind, detail
    if "submission" in head:
        return None, "SUB", detail
    if head.startswith(("ko", "tko")) or "knockout" in head:
        if "doctor" in lowered:
            return None, "DOC", detail
        return None, "KO/TKO", detail
    if head.startswith(("dq", "disqualification")):
        return None, "DQ", detail
    raise ParseError(f"unrecognised method: {raw!r}")


def parse_event_page(html: str) -> EventCard:
    tree = LexborHTMLParser(html)

    infobox = tree.css_first("table.infobox")
    if infobox is None:
        raise ParseError("event page has no infobox")
    facts: dict[str, str] = {}
    title = ""
    for row in infobox.css("tr"):
        header, value = row.css_first("th"), row.css_first("td")
        if header is not None and value is None and not title:
            title = _text(header)
        elif header is not None and value is not None:
            facts[_text(header)] = _text(value)
    iso = re.search(r"\(\s*(\d{4}-\d{2}-\d{2})\s*\)", facts.get("Date", ""))
    if not title or not iso:
        raise ParseError("event infobox lacks a title or an ISO date")

    # An event announced without any bouts yet has an infobox but no card table.
    card = tree.css_first("table.toccolours")
    bouts: list[CardBout] = []
    segment: str | None = None
    for row in card.css("tr") if card is not None else ():
        headers = row.css("th")
        cells = row.css("td")
        if headers and not cells:
            if len(headers) == 1:
                segment = re.sub(r"\s*\(.*\)$", "", _text(headers[0])) or None
            continue
        if len(cells) < 4:
            continue
        verb = _text(cells[2]).lower().rstrip(".")
        if verb not in ("vs", "def"):
            continue
        name_a, name_b = _text(cells[1]), _text(cells[3])
        marks = {m.lower() for m in _CHAMPION.findall(f"{name_a} {name_b}")}
        name_a = _strip_refs(_CHAMPION.sub("", name_a)).strip()
        name_b = _strip_refs(_CHAMPION.sub("", name_b)).strip()
        if not name_a or not name_b:
            continue

        outcome = method = detail = None
        end_round = end_time = None
        if len(cells) >= 7 and _text(cells[4]):
            override, method, detail = _method(_text(cells[4]))
            outcome = override or ("a" if verb == "def" else None)
            if outcome is None:
                raise ParseError(f"{name_a} vs. {name_b}: a method is posted but no winner")
            round_text, time_text = _strip_refs(_text(cells[5])), _strip_refs(_text(cells[6]))
            end_round = int(round_text) if round_text.isdigit() else None
            end_time = normalize.parse_clock(time_text) if time_text else None

        bouts.append(CardBout(
            position=len(bouts) + 1, segment=segment,
            weight_class=_strip_refs(_text(cells[0])),
            fighter_a=name_a, fighter_a_page=_page(cells[1]),
            fighter_b=name_b, fighter_b_page=_page(cells[3]),
            is_title_fight=bool(marks), is_interim_title="ic" in marks and "c" not in marks,
            outcome=outcome, method=method, method_detail=detail,
            end_round=end_round, end_time_s=end_time,
        ))
    return EventCard(
        title=title, event_date=date.fromisoformat(iso.group(1)),
        venue=facts.get("Venue") or None, city=facts.get("City") or None, bouts=tuple(bouts),
    )
