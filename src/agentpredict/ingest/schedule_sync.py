"""Keep the schedule and results in step with Wikipedia.

One pass (:func:`sync_schedule`):

1. read the "Scheduled events" list and upsert each event;
2. for every listed event with an article, and every event of ours that is
   past its date but still ``scheduled``, read the event page and upsert its
   bouts — announced bouts as ``scheduled``, decided bouts as ``completed``;
3. mark bouts that have left a card, and events that have left the list, as
   ``cancelled``.

Everything is idempotent; a pass that finds nothing new writes nothing.

Identity is the delicate part, because Wikipedia identifies things by article
title and titles change ("UFC Fight Night 301" becomes "UFC Fight Night: A vs.
B"; a fighter gains an article). So:

* an event whose title is unknown is matched to the event we already hold on
  that date under a title that has since vanished from the list;
* a fighter is keyed by article title when linked and by normalised name
  otherwise, and both keys are attached to the same fighter once seen;
* a bout is keyed by our own event and fighter ids, which never change.

Safety valves: an empty or sharply shrunken card cancels nothing (blanked or
vandalised pages are a fact of life on a wiki) and is reported instead.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass, field
from datetime import date, timedelta
from urllib.parse import quote

from agentpredict import normalize
from agentpredict.fetch import Fetcher, FetchError
from agentpredict.ingest import load, wikipedia
from agentpredict.ingest.identity import find_fighter, name_key
from agentpredict.ingest.records import EventRecord, FighterRecord, FightRecord

__all__ = ["SyncReport", "sync_schedule", "sync_event_page", "apply_card", "EVENT_LIST_URL"]

SOURCE = wikipedia.SOURCE
WIKI = "https://en.wikipedia.org/wiki/"
EVENT_LIST_URL = WIKI + "List_of_UFC_events"

# A card that loses more than this share of its scheduled bouts in one pass is
# treated as a damaged page rather than as that many cancellations.
_MAX_CANCEL_SHARE = 0.5


@dataclass
class SyncReport:
    events_listed: int = 0
    pages_read: int = 0
    bouts_scheduled: int = 0          # newly created scheduled bouts
    bouts_completed: int = 0          # bouts that gained a result in this pass
    bouts_cancelled: int = 0
    events_cancelled: int = 0
    new_fighters: list[str] = field(default_factory=list)
    loose_matches: list[str] = field(default_factory=list)   # "wiki name → our name (tier)"
    warnings: list[str] = field(default_factory=list)

    def as_dict(self) -> dict:
        return dict(self.__dict__)


def page_url(page: str) -> str:
    return WIKI + quote(page, safe="():_,.'!-")


# ── identity ─────────────────────────────────────────────────────────────────


def _fighter_id(conn, name: str, page: str | None, weight_class: str, on: date,
                report: SyncReport) -> int:
    """Our fighter for a name on a card, creating one only for a true newcomer.

    The key is the article title when the name is linked and the normalised
    name otherwise; a fighter seen both ways ends up with both keys.
    """
    key = page or f"name:{name_key(name)}"
    fighter_id = load.resolve(conn, "fighter", SOURCE, key)
    if fighter_id is not None:
        return fighter_id
    match = find_fighter(conn, name, weight_class=weight_class, on=on)
    if match.fighter_id is None:
        report.new_fighters.append(name)
        return load.upsert_fighter(conn, FighterRecord(SOURCE, key, name), match_existing=False)
    if match.method != "exact" or match.ambiguous:
        ours = conn.execute(
            "SELECT name FROM fighters WHERE fighter_id = ?", (match.fighter_id,)
        ).fetchone()[0]
        note = f"{match.method}, {match.candidates} candidates" if match.ambiguous else match.method
        report.loose_matches.append(f"{name} → {ours} ({note})")
    load.link_fighter(conn, SOURCE, key, match.fighter_id, matched_by=match.method)
    return match.fighter_id


def _source_key(conn, entity: str, entity_id: int) -> str:
    """A key under which Wikipedia already knows one of our entities."""
    return conn.execute(
        f"SELECT source_key FROM {entity}_xref WHERE {entity}_id = ? AND source = ? "
        "ORDER BY rowid LIMIT 1",
        (entity_id, SOURCE),
    ).fetchone()[0]


def _adopt_retitled_event(conn, key: str, event_date: date, live_keys: set[str]) -> None:
    """Point a new article title at the event it used to be listed under.

    Applies only when exactly one of our Wikipedia-described events falls on
    that date and none of its known titles is still in use.
    """
    if load.resolve(conn, "event", SOURCE, key) is not None:
        return
    rows = conn.execute(
        """SELECT e.event_id, x.source_key FROM events e JOIN event_xref x USING (event_id)
           WHERE x.source = ? AND e.event_date = ? AND e.status <> 'cancelled'""",
        (SOURCE, event_date.isoformat()),
    ).fetchall()
    event_ids = {r[0] for r in rows}
    if len(event_ids) == 1 and not ({r[1] for r in rows} & live_keys):
        conn.execute(
            "INSERT INTO event_xref (source, source_key, event_id) VALUES (?, ?, ?)",
            (SOURCE, key, event_ids.pop()),
        )


# ── applying one card ────────────────────────────────────────────────────────


def _bout_label(bout: wikipedia.CardBout) -> str:
    division = bout.weight_class
    if division.lower().startswith("catchweight"):
        division = "Catch Weight"
    if bout.is_interim_title:
        return f"UFC Interim {division} Title Bout"
    if bout.is_title_fight:
        return f"UFC {division} Title Bout"
    return f"{division} Bout"


def _time_format(bout: wikipedia.CardBout) -> str:
    """Wikipedia does not print the scheduled distance, so apply the UFC's rule:
    main events and title fights are five rounds, everything else three. A bout
    that ended later than round three was plainly a five-rounder."""
    five = bout.position == 1 or bout.is_title_fight or (bout.end_round or 0) > 3
    return "5 Rnd (5-5-5-5-5)" if five else "3 Rnd (5-5-5)"


def apply_card(conn: sqlite3.Connection, key: str, card: wikipedia.EventCard, *, today: date,
               report: SyncReport, doc_id: int | None = None,
               live_keys: set[str] | None = None) -> int:
    """Write one parsed event page to the database; returns our event id."""
    _adopt_retitled_event(conn, key, card.event_date, live_keys if live_keys is not None else {key})
    finished = card.has_results and card.event_date <= today
    location = ", ".join(p for p in (card.venue, card.city) if p) or None
    event_id = load.upsert_event(conn, EventRecord(
        SOURCE, key, card.title, card.event_date, location,
        status="completed" if finished else "scheduled", doc_id=doc_id))

    held = dict(conn.execute(
        "SELECT fight_id, status FROM fights WHERE event_id = ?", (event_id,)).fetchall())
    seen: set[int] = set()
    for bout in card.bouts:
        a_id = _fighter_id(conn, bout.fighter_a, bout.fighter_a_page, bout.weight_class,
                           card.event_date, report)
        b_id = _fighter_id(conn, bout.fighter_b, bout.fighter_b_page, bout.weight_class,
                           card.event_date, report)
        if a_id == b_id:
            report.warnings.append(f"{card.title}: {bout.fighter_a} and {bout.fighter_b} "
                                   "resolved to the same fighter; bout skipped")
            continue
        low, high = sorted((a_id, b_id))
        decided = bout.outcome is not None and card.event_date <= today
        outcome = bout.outcome if decided else None
        if decided and name_key(bout.fighter_b) < name_key(bout.fighter_a):
            # A results table lists the winner first. If this bout is new to us
            # that order would become the stored A/B order and encode the
            # result, so decided bouts are always submitted in name order
            # (ids will not do: newcomers are numbered in listing order).
            a_id, b_id = b_id, a_id
            outcome = {"a": "b"}.get(outcome, outcome)
        fight_id = load.upsert_fight(conn, FightRecord(
            source=SOURCE, key=f"{event_id}:{low}-{high}", event_key=key,
            fighter_a_key=_source_key(conn, "fighter", a_id),
            fighter_b_key=_source_key(conn, "fighter", b_id),
            status="completed" if decided else "scheduled",
            card_position=bout.position, bout_label=_bout_label(bout),
            time_format=_time_format(bout),
            outcome=outcome,
            method=bout.method if decided else None,
            method_detail=bout.method_detail if decided else None,
            end_round=bout.end_round if decided else None,
            end_time_s=bout.end_time_s if decided else None,
            doc_id=doc_id))
        seen.add(fight_id)
        status = conn.execute(
            "SELECT status FROM fights WHERE fight_id = ?", (fight_id,)).fetchone()[0]
        if fight_id not in held and status == "scheduled":
            report.bouts_scheduled += 1
        elif status == "completed" and held.get(fight_id) != "completed":
            report.bouts_completed += 1

    _cancel_missing_bouts(conn, event_id, card, seen, report)
    return event_id


def _cancel_missing_bouts(conn, event_id: int, card, seen: set[int], report: SyncReport) -> None:
    listed = [r[0] for r in conn.execute(
        """SELECT DISTINCT f.fight_id FROM fights f JOIN fight_xref x USING (fight_id)
           WHERE f.event_id = ? AND f.status = 'scheduled' AND x.source = ?""",
        (event_id, SOURCE))]
    missing = [fight_id for fight_id in listed if fight_id not in seen]
    if not missing:
        return
    if not card.bouts or len(missing) > _MAX_CANCEL_SHARE * len(listed):
        report.warnings.append(
            f"{card.title}: {len(missing)} of {len(listed)} scheduled bouts are missing from "
            "the page; treated as a damaged page, nothing cancelled")
        return
    conn.executemany(
        "UPDATE fights SET status = 'cancelled', "
        "updated_at = strftime('%Y-%m-%dT%H:%M:%SZ', 'now') WHERE fight_id = ?",
        [(fight_id,) for fight_id in missing])
    report.bouts_cancelled += len(missing)


# ── the pass ─────────────────────────────────────────────────────────────────


def sync_event_page(conn: sqlite3.Connection, fetcher: Fetcher, page: str, *, today: date,
                    report: SyncReport, max_age: timedelta | None,
                    live_keys: set[str] | None = None) -> int | None:
    try:
        doc = fetcher.fetch(page_url(page), source=SOURCE, kind="event", max_age=max_age)
        card = wikipedia.parse_event_page(doc.text)
    except (FetchError, wikipedia.ParseError) as exc:
        report.warnings.append(f"{page}: {exc}")
        return None
    report.pages_read += 1
    with conn:
        return apply_card(conn, page, card, today=today, report=report, doc_id=doc.doc_id,
                          live_keys=live_keys)


def sync_schedule(conn: sqlite3.Connection, fetcher: Fetcher, *, today: date | None = None,
                  max_age: timedelta | None = timedelta(hours=1)) -> SyncReport:
    today = today or date.today()
    report = SyncReport()
    listing = fetcher.fetch(EVENT_LIST_URL, source=SOURCE, kind="event_list", max_age=max_age)
    listed = wikipedia.parse_event_list(listing.text)
    report.events_listed = len(listed)

    def key_of(event: wikipedia.ListedEvent) -> str:
        return event.page or f"title:{normalize.slugify(event.title)}"

    live_keys = {key_of(e) for e in listed}

    # 1. Results first: events of ours that should have happened by now.
    overdue = [r[0] for r in conn.execute(
        """SELECT DISTINCT x.source_key FROM events e JOIN event_xref x USING (event_id)
           WHERE x.source = ? AND e.status = 'scheduled' AND e.event_date <= ?
             AND x.source_key NOT LIKE 'title:%'
           ORDER BY e.event_date""", (SOURCE, today.isoformat()))]
    for page in overdue:
        sync_event_page(conn, fetcher, page, today=today, report=report, max_age=max_age,
                        live_keys=live_keys | {page})

    # 2. The announced schedule, soonest first.
    for event in sorted(listed, key=lambda e: e.event_date):
        key = key_of(event)
        with conn:
            # The list is authoritative only until the event's own page has been
            # read; after that the page (which may word the title differently) is.
            _adopt_retitled_event(conn, key, event.event_date, live_keys)
            if event.page is None or load.resolve(conn, "event", SOURCE, key) is None:
                load.upsert_event(conn, EventRecord(
                    SOURCE, key, event.title, event.event_date, status="scheduled",
                    doc_id=listing.doc_id))
        if event.page is not None and event.page not in overdue:
            sync_event_page(conn, fetcher, event.page, today=today, report=report,
                            max_age=max_age, live_keys=live_keys)

    # 3. Future events that are no longer announced anywhere on the list.
    if listed:
        with conn:
            _cancel_delisted_events(conn, live_keys, today, report)
    return report


def _cancel_delisted_events(conn, live_keys: set[str], today: date, report: SyncReport) -> None:
    rows = conn.execute(
        """SELECT e.event_id, e.name, x.source_key FROM events e JOIN event_xref x USING (event_id)
           WHERE x.source = ? AND e.status = 'scheduled' AND e.event_date > ?""",
        (SOURCE, today.isoformat())).fetchall()
    keys_by_event: dict[int, set[str]] = {}
    names = {}
    for event_id, name, key in rows:
        keys_by_event.setdefault(event_id, set()).add(key)
        names[event_id] = name
    for event_id, keys in keys_by_event.items():
        if keys & live_keys or load.owner(conn, "event", event_id) != SOURCE:
            continue
        now = "strftime('%Y-%m-%dT%H:%M:%SZ', 'now')"
        conn.execute(f"UPDATE events SET status = 'cancelled', updated_at = {now} "
                     "WHERE event_id = ?", (event_id,))
        conn.execute(f"UPDATE fights SET status = 'cancelled', updated_at = {now} "
                     "WHERE event_id = ? AND status = 'scheduled'", (event_id,))
        report.events_cancelled += 1
        report.warnings.append(f"{names[event_id]}: no longer on the schedule; marked cancelled")
