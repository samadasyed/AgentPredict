"""Machine-readable views of the schedule: an Atom feed and an iCalendar file.

Both are built from the same queries as the pages and carry nothing a page
does not. The feed lists report cards (newest first) and then upcoming
cards; the calendar has one all-day entry per upcoming card, because the
schedule source gives a date and no reliable start time.
"""

from __future__ import annotations

import sqlite3
from datetime import date, timedelta
from xml.sax.saxutils import escape

from agentpredict import grading
from agentpredict.web import queries, reportcard

__all__ = ["atom", "calendar"]

_MAX_REPORTS = 20


def _entry(title: str, url: str, updated: str, summary: str) -> str:
    return (f"<entry><title>{escape(title)}</title><link href=\"{escape(url)}\"/>"
            f"<id>{escape(url)}</id><updated>{updated}</updated>"
            f"<summary>{escape(summary)}</summary></entry>")


def atom(conn: sqlite3.Connection, *, base_url: str, site_name: str, today: date) -> str:
    entries, stamps = [], []
    for card in grading.index(conn)[:_MAX_REPORTS]:
        event = card.body["event"]
        results = "; ".join(f"{queries._label(f['forecaster'])} picked {reportcard.tally(f)} winners"
                            for f in card.body["forecasters"]) or "no fight could be scored"
        entries.append(_entry(f"Report card: {event['name']}",
                              f"{base_url}/events/{event['slug']}/report", card.created_at,
                              f"{results}."))
        stamps.append(card.created_at)
    for event in queries.upcoming_events(conn, today):
        bouts = event["bouts"] or 0
        summary = (f"{event['event_date']}"
                   + (f", {event['location']}" if event["location"] else "")
                   + (f". {bouts} fight{'s' if bouts != 1 else ''} announced"
                      + (f", headlined by {event['headliner']}" if event["headliner"] else "")
                      if bouts else ". No fights announced yet") + ".")
        entries.append(_entry(event["name"], f"{base_url}/events/{event['slug']}",
                              event["updated_at"], summary))
        stamps.append(event["updated_at"])
    updated = max(stamps, default=f"{today.isoformat()}T00:00:00Z")
    return ('<?xml version="1.0" encoding="utf-8"?>'
            '<feed xmlns="http://www.w3.org/2005/Atom">'
            f"<title>{escape(site_name)}: cards and report cards</title>"
            f'<link href="{escape(base_url)}/"/><link rel="self" href="{escape(base_url)}/feed.xml"/>'
            f"<id>{escape(base_url)}/</id><updated>{updated}</updated>"
            f"<author><name>{escape(site_name)}</name></author>"
            + "".join(entries) + "</feed>")


_ICS_ESCAPES = str.maketrans({"\\": r"\\", ";": r"\;", ",": r"\,", "\n": r"\n", "\r": ""})


def _ics_text(value: str) -> str:
    """Escape a value for an iCalendar TEXT property (RFC 5545, section 3.3.11)."""
    return value.translate(_ICS_ESCAPES)


def _fold(line: str) -> str:
    """RFC 5545 line folding: at most 75 octets a line, continuation lines start with a space."""
    raw, parts = line.encode(), []
    while len(raw) > 75:
        cut = 75
        while cut > 0 and (raw[cut] & 0xC0) == 0x80:     # never split a UTF-8 character
            cut -= 1
        parts.append(raw[:cut].decode())
        raw = b" " + raw[cut:]
    parts.append(raw.decode())
    return "\r\n".join(parts)


def calendar(conn: sqlite3.Connection, *, base_url: str, site_name: str, today: date) -> str:
    host = base_url.split("://", 1)[-1].split("/", 1)[0]
    lines = ["BEGIN:VCALENDAR", "VERSION:2.0", f"PRODID:-//{_ics_text(site_name)}//Schedule//EN",
             "CALSCALE:GREGORIAN", f"X-WR-CALNAME:{_ics_text(site_name)}: UFC cards"]
    for event in queries.upcoming_events(conn, today):
        on = date.fromisoformat(event["event_date"])
        stamp = event["updated_at"].replace("-", "").replace(":", "")
        description = (f"Headliner: {event['headliner']}. " if event["headliner"] else "") + \
            f"Forecasts: {base_url}/events/{event['slug']}"
        lines += ["BEGIN:VEVENT", f"UID:event-{event['event_id']}@{host}", f"DTSTAMP:{stamp}",
                  f"DTSTART;VALUE=DATE:{on:%Y%m%d}",
                  f"DTEND;VALUE=DATE:{on + timedelta(days=1):%Y%m%d}",
                  f"SUMMARY:{_ics_text(event['name'])}"]
        if event["location"]:
            lines.append(f"LOCATION:{_ics_text(event['location'])}")
        lines += [f"DESCRIPTION:{_ics_text(description)}",
                  f"URL:{base_url}/events/{event['slug']}", "END:VEVENT"]
    lines.append("END:VCALENDAR")
    return "\r\n".join(_fold(line) for line in lines) + "\r\n"
