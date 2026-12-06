"""Archive Polymarket's UFC moneylines and tie each market to one of our bouts.

One pass (:func:`sync_polymarket`):

1. read the open ``ufc``-tagged events and keep every moneyline market;
2. match unmatched markets to a bout (by date and both fighters' names);
3. append one snapshot per market (bid, ask, last trade, volume, liquidity);
4. for markets that have left the open list, read the event once more to
   record when it closed and how it resolved.

The raw API response is stored by the fetcher like every other document, so
snapshots can be re-derived. Nothing here decides whether a price is
trustworthy — that is :mod:`agentpredict.markets.quality` — and nothing here
writes to the forecast ledger.
"""

from __future__ import annotations

import json
import sqlite3
from dataclasses import dataclass, field
from datetime import datetime, timedelta

from agentpredict.fetch import Fetcher, FetchError
from agentpredict.ingest.identity import backfill_name_keys, match_tier, name_key
from agentpredict.markets import polymarket, quality
from agentpredict.markets.polymarket import VENUE, Moneyline

__all__ = ["ArchiveReport", "MarketView", "sync_polymarket", "record", "match_bout",
           "market_view"]

_MAX_PAGES = 10
_TIER_RANK = {"exact": 0, "reordered": 1, "subset": 2, "fuzzy": 3, "surname": 4}
# How long after a market was last listed we keep asking how it resolved.
_RESOLUTION_WINDOW = timedelta(days=14)


@dataclass
class ArchiveReport:
    markets_listed: int = 0
    new_markets: int = 0
    snapshots: int = 0
    newly_matched: list[str] = field(default_factory=list)
    unmatched: list[str] = field(default_factory=list)
    resolved: int = 0
    warnings: list[str] = field(default_factory=list)

    def as_dict(self) -> dict:
        return dict(self.__dict__)


def _iso(moment: datetime | None) -> str | None:
    return moment.strftime("%Y-%m-%dT%H:%M:%SZ") if moment else None


# ── matching a market to a bout ──────────────────────────────────────────────


def match_bout(conn: sqlite3.Connection, market: Moneyline) -> tuple[int, bool, str] | None:
    """The bout a market is about: ``(fight_id, outcome0_is_a, method)`` or None.

    Candidates are live bouts within a day of the venue's start time (venues
    and Wikipedia disagree on the calendar date for cards outside the US).
    Both fighters must match by name; the looser name tiers are safe here
    because the candidates are a single weekend's bouts. If exactly one bout
    remains on surnames alone, that is accepted last and labelled as such.
    """
    if market.starts_at is None:
        return None
    backfill_name_keys(conn)
    day = market.starts_at.date()
    rows = conn.execute(
        """SELECT f.fight_id, a.name_key, b.name_key
           FROM fights f JOIN events e USING (event_id)
           JOIN fighters a ON a.fighter_id = f.fighter_a_id
           JOIN fighters b ON b.fighter_id = f.fighter_b_id
           WHERE f.status <> 'cancelled' AND e.event_date BETWEEN ? AND ?""",
        ((day - timedelta(days=1)).isoformat(), (day + timedelta(days=1)).isoformat()),
    ).fetchall()
    first, second = (name_key(o) for o in market.outcomes)
    if not first or not second or first == second:
        return None

    def tier(mine: str, theirs: str, surnames_only: bool) -> str | None:
        if surnames_only:
            return "surname" if mine.split()[-1] == theirs.split()[-1] else None
        return match_tier(mine, theirs)

    for surnames_only in (False, True):
        hits: list[tuple[int, bool, str]] = []
        for fight_id, key_a, key_b in rows:
            for outcome0_is_a, (x, y) in ((True, (key_a, key_b)), (False, (key_b, key_a))):
                t0, t1 = tier(first, x, surnames_only), tier(second, y, surnames_only)
                if t0 and t1:
                    hits.append((fight_id, outcome0_is_a, max(t0, t1, key=_TIER_RANK.__getitem__)))
        if len({h[0] for h in hits}) == 1:
            return hits[0]
        if hits:
            return None  # several bouts fit: refuse to guess
    return None


# ── storing ──────────────────────────────────────────────────────────────────


def record(conn: sqlite3.Connection, market: Moneyline, observed_at: datetime, *,
           doc_id: int | None, report: ArchiveReport) -> int:
    """Upsert one market, try to match it, and append its snapshot."""
    seen = _iso(observed_at)
    row = conn.execute(
        "SELECT market_id, fight_id FROM markets WHERE venue = ? AND venue_market_id = ?",
        (VENUE, market.condition_id),
    ).fetchone()
    if row is None:
        market_id = conn.execute(
            """INSERT INTO markets (venue, venue_market_id, venue_slug, title, outcome0, outcome1,
                                    token0, token1, starts_at, first_seen_at, last_seen_at)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (VENUE, market.condition_id, market.event_slug, market.title, *market.outcomes,
             *market.tokens, _iso(market.starts_at), seen, seen),
        ).lastrowid
        fight_id = None
        report.new_markets += 1
    else:
        market_id, fight_id = row
        conn.execute(
            """UPDATE markets SET title = ?, starts_at = ?, venue_slug = ?,
                                  last_seen_at = MAX(last_seen_at, ?)
               WHERE market_id = ?""",
            (market.title, _iso(market.starts_at), market.event_slug, seen, market_id),
        )

    if fight_id is None:
        match = match_bout(conn, market)
        if match is not None:
            conn.execute(
                "UPDATE markets SET fight_id = ?, outcome0_is_a = ?, matched_by = ? "
                "WHERE market_id = ?",
                (match[0], int(match[1]), match[2], market_id),
            )
            report.newly_matched.append(f"{market.title} [{match[2]}]")
        else:
            report.unmatched.append(market.title)

    if not market.closed:
        cur = conn.execute(
            """INSERT OR IGNORE INTO market_snapshots
                   (market_id, observed_at, best_bid, best_ask, last_trade, volume, liquidity, doc_id)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
            (market_id, seen, market.best_bid, market.best_ask, market.last_trade,
             market.volume, market.liquidity, doc_id),
        )
        report.snapshots += cur.rowcount
    else:
        cur = conn.execute(
            "UPDATE markets SET closed_at = ?, resolution = ? WHERE market_id = ? "
            "AND closed_at IS NULL",
            (_iso(market.closed_at) or seen, market.resolution, market_id),
        )
        report.resolved += cur.rowcount
    return market_id


def sync_polymarket(conn: sqlite3.Connection, fetcher: Fetcher, *,
                    max_age: timedelta | None = timedelta(minutes=5)) -> ArchiveReport:
    report = ArchiveReport()
    listed: set[str] = set()
    observed_at = None
    for page in range(_MAX_PAGES):
        doc = fetcher.fetch(polymarket.open_events_url(page * polymarket.PAGE_SIZE),
                            source=VENUE, kind="events_open", max_age=max_age)
        payload = json.loads(doc.text)
        observed_at = doc.fetched_at
        with conn:
            for market in polymarket.parse_events(payload):
                listed.add(market.condition_id)
                record(conn, market, doc.fetched_at, doc_id=doc.doc_id, report=report)
        if not polymarket.has_more(payload):
            break
    else:
        report.warnings.append(f"stopped after {_MAX_PAGES} pages; the listing may be incomplete")
    report.markets_listed = len(listed)

    # Markets that have dropped off the open list: find out how they ended.
    if observed_at is not None:
        cutoff = _iso(observed_at - _RESOLUTION_WINDOW)
        gone = conn.execute(
            """SELECT DISTINCT venue_slug FROM markets
               WHERE venue = ? AND closed_at IS NULL AND venue_slug <> '' AND last_seen_at >= ?
                 AND venue_market_id NOT IN (SELECT value FROM json_each(?))""",
            (VENUE, cutoff, json.dumps(sorted(listed))),
        ).fetchall()
        for (slug,) in gone:
            try:
                doc = fetcher.fetch(polymarket.event_url(slug), source=VENUE, kind="event",
                                    max_age=max_age)
            except FetchError as exc:
                report.warnings.append(f"{slug}: {exc}")
                continue
            with conn:
                for market in polymarket.parse_events(json.loads(doc.text)):
                    if market.closed:
                        record(conn, market, doc.fetched_at, doc_id=doc.doc_id, report=report)
    return report


# ── reading ──────────────────────────────────────────────────────────────────


@dataclass(frozen=True)
class MarketView:
    """The latest look at a bout's market, expressed for the bout's fighter A."""

    venue: str
    observed_at: str
    prob_a: float | None      # midpoint; None when the book is one-sided
    spread: float | None
    volume: float | None
    firm: bool                # passes the quality rule; safe to grade as a forecast
    reason: str | None
    venue_slug: str | None


def market_view(conn: sqlite3.Connection, fight_id: int, *, venue: str = VENUE,
                as_of: str | None = None) -> MarketView | None:
    """Latest snapshot for a bout (optionally the latest at or before ``as_of``)."""
    row = conn.execute(
        """SELECT m.outcome0_is_a, m.venue_slug, s.observed_at, s.best_bid, s.best_ask, s.volume
           FROM markets m JOIN market_snapshots s USING (market_id)
           WHERE m.fight_id = ? AND m.venue = ? AND (? IS NULL OR s.observed_at <= ?)
           ORDER BY s.observed_at DESC LIMIT 1""",
        (fight_id, venue, as_of, as_of),
    ).fetchone()
    if row is None:
        return None
    outcome0_is_a, slug, observed_at, bid, ask, volume = row
    quote = quality.assess(bid, ask, volume)
    prob = quote.mid
    if prob is not None and not outcome0_is_a:
        prob = round(1.0 - prob, 6)
    return MarketView(venue, observed_at, prob, quote.spread, volume, quote.firm, quote.reason, slug)
