"""Keep each open market's price series, so line movement can be drawn.

The hourly archive (:mod:`agentpredict.markets.archive`) records what the order
book looked like when we asked. The venue also publishes each instrument's
price as a series; this module copies that series for every market matched to
a bout, first as far back as one request reaches and then only what is new.
"""

from __future__ import annotations

import sqlite3
from dataclasses import asdict, dataclass, field
from datetime import UTC, datetime, timedelta

from agentpredict.fetch import Fetcher, FetchError
from agentpredict.markets import polymarket
from agentpredict.markets.archive import VENUE

__all__ = ["HistoryReport", "PricePoint", "sync_price_history", "series", "card_is_near",
           "FIRST_WINDOW"]

FIRST_WINDOW = timedelta(days=13)        # the venue refuses windows much over two weeks
_AFTER_CLOSE = timedelta(days=2)         # keep reading this long after a market closes


@dataclass
class HistoryReport:
    markets_read: int = 0
    points_added: int = 0
    warnings: list[str] = field(default_factory=list)

    def as_dict(self) -> dict:
        return asdict(self)


@dataclass(frozen=True)
class PricePoint:
    at: datetime
    prob_a: float                        # the market's price for the bout's fighter A


def card_is_near(conn: sqlite3.Connection, *, now: datetime | None = None) -> bool:
    """True from the day before a card to the day after it (UTC dates): weigh-ins, fight
    night and the hours after, which is when prices move and are worth reading often."""
    today = (now or datetime.now(UTC)).date()
    return conn.execute(
        "SELECT 1 FROM events WHERE event_date BETWEEN ? AND ? LIMIT 1",
        ((today - timedelta(days=1)).isoformat(), (today + timedelta(days=1)).isoformat()),
    ).fetchone() is not None


def sync_price_history(conn: sqlite3.Connection, fetcher: Fetcher, *,
                       now: datetime | None = None) -> HistoryReport:
    now = now or datetime.now(UTC)
    end = int(now.timestamp()) // 60 * 60
    report = HistoryReport()
    markets = conn.execute(
        """SELECT m.market_id, m.title, m.token0,
                  (SELECT MAX(t) FROM market_price_history h WHERE h.market_id = m.market_id) AS last_t
           FROM markets m
           WHERE m.venue = ? AND m.token0 IS NOT NULL AND m.fight_id IS NOT NULL
             AND (m.closed_at IS NULL OR m.closed_at >= ?)
           ORDER BY m.market_id""",
        (VENUE, (now - _AFTER_CLOSE).strftime("%Y-%m-%dT%H:%M:%SZ"))).fetchall()
    for market_id, title, token, last_t in markets:
        earliest = end - int(FIRST_WINDOW.total_seconds())
        start = max(last_t + 1, earliest) if last_t is not None else earliest
        if start >= end:
            continue
        try:
            doc = fetcher.fetch(polymarket.price_history_url(token, start, end), source=VENUE,
                                kind="price_history")    # the window is in the URL
            points = polymarket.parse_price_history(doc.text)
        except (FetchError, polymarket.ParseError) as exc:
            report.warnings.append(f"{title}: {exc}")
            continue
        with conn:
            before = conn.total_changes
            conn.executemany(
                "INSERT OR IGNORE INTO market_price_history (market_id, t, price0, doc_id) "
                "VALUES (?, ?, ?, ?)", [(market_id, t, p, doc.doc_id) for t, p in points])
            report.points_added += conn.total_changes - before
        report.markets_read += 1
    return report


def series(conn: sqlite3.Connection, fight_id: int, *, since: datetime | None = None,
           venue: str = VENUE) -> list[PricePoint]:
    """The price of the bout's fighter A over time, oldest first."""
    rows = conn.execute(
        """SELECT h.t, CASE WHEN m.outcome0_is_a THEN h.price0 ELSE 1.0 - h.price0 END
           FROM market_price_history h JOIN markets m USING (market_id)
           WHERE m.fight_id = ? AND m.venue = ? AND m.outcome0_is_a IS NOT NULL AND h.t >= ?
           ORDER BY h.t""",
        (fight_id, venue, int(since.timestamp()) if since else 0)).fetchall()
    return [PricePoint(datetime.fromtimestamp(t, UTC), p) for t, p in rows]
