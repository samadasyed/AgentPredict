"""Polymarket's public Gamma API: UFC "who wins" markets.

Pure parsing (JSON in, dataclasses out); fetching and storage are in
:mod:`agentpredict.markets.archive`.

Since November 2025 Polymarket lists one *event* per bout, titled
``"<card>: <A> vs. <B> (<weight class>, <card segment>)"``, holding a
``moneyline`` market plus proposition markets. Only the moneyline is used.
The ``ufc`` tag also carries futures, novelty markets and other promotions;
those are skipped here (no moneyline) or simply never match one of our bouts.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from datetime import UTC, datetime
from urllib.parse import urlencode

__all__ = ["Moneyline", "parse_events", "open_events_url", "event_url", "price_history_url",
           "parse_price_history", "VENUE", "ParseError"]

VENUE = "polymarket"
GAMMA = "https://gamma-api.polymarket.com"
CLOB = "https://clob.polymarket.com"
PAGE_SIZE = 100


class ParseError(Exception):
    pass


def open_events_url(offset: int = 0) -> str:
    query = {"tag_slug": "ufc", "closed": "false", "limit": PAGE_SIZE}
    if offset:
        query["offset"] = offset
    return f"{GAMMA}/events/pagination?{urlencode(query)}"


def event_url(slug: str) -> str:
    return f"{GAMMA}/events/slug/{slug}"


def price_history_url(token: str, start_ts: int, end_ts: int, *, fidelity: int = 10) -> str:
    """One instrument's price series between two epoch seconds, a point about every
    ``fidelity`` minutes. The venue refuses a window much longer than two weeks."""
    query = {"market": token, "startTs": start_ts, "endTs": end_ts, "fidelity": fidelity}
    return f"{CLOB}/prices-history?{urlencode(query)}"


def parse_price_history(text: str) -> list[tuple[int, float]]:
    """``[(epoch seconds, price 0..1)]`` in time order, one point per timestamp."""
    try:
        history = json.loads(text)["history"]
        points = {int(p["t"]): float(p["p"]) for p in history}
    except (KeyError, TypeError, ValueError) as exc:
        raise ParseError(f"price history not in the expected shape: {exc}") from None
    if any(not 0.0 <= price <= 1.0 for price in points.values()):
        raise ParseError("price outside 0..1")
    return sorted(points.items())


@dataclass(frozen=True)
class Moneyline:
    condition_id: str
    event_slug: str
    title: str
    outcomes: tuple[str, str]
    tokens: tuple[str | None, str | None]
    weight_class: str | None       # from the title, when present
    starts_at: datetime | None     # venue's stated start (unreliable; see archive)
    best_bid: float | None         # all prices are for outcomes[0]
    best_ask: float | None
    last_trade: float | None
    volume: float | None
    liquidity: float | None
    closed: bool
    closed_at: datetime | None
    resolution: str | None         # 'outcome0' | 'outcome1' | 'split' once resolved


_TITLE_DETAIL = re.compile(r"\(([^,()]+),[^()]*\)\s*$")


def _json_list(value) -> list:
    """Gamma encodes several list fields as JSON strings."""
    if value is None:
        return []
    if isinstance(value, str):
        try:
            value = json.loads(value)
        except json.JSONDecodeError as exc:
            raise ParseError(f"not a JSON list: {value[:60]!r}") from exc
    return list(value)


def _number(value) -> float | None:
    if value is None or value == "":
        return None
    return float(value)


def _when(value) -> datetime | None:
    """'2026-12-12 21:00:00+00' or '2026-12-12T21:00:00Z' → aware UTC datetime."""
    if not value:
        return None
    text = str(value).strip().replace(" ", "T", 1).replace("Z", "+00:00")
    if re.search(r"[+-]\d\d$", text):
        text += ":00"
    parsed = datetime.fromisoformat(text)
    return parsed.astimezone(UTC) if parsed.tzinfo else parsed.replace(tzinfo=UTC)


def _resolution(market: dict) -> str | None:
    if not market.get("closed"):
        return None
    prices = [_number(p) for p in _json_list(market.get("outcomePrices"))]
    if len(prices) != 2 or None in prices:
        return None
    if prices[0] >= 0.99:
        return "outcome0"
    if prices[1] >= 0.99:
        return "outcome1"
    # Draws, no contests and cancelled bouts settle 50-50.
    return "split" if abs(prices[0] - 0.5) < 0.01 else None


def parse_events(payload: dict | list) -> list[Moneyline]:
    """Every two-way moneyline market in an events response or a single event."""
    if isinstance(payload, dict) and "data" in payload:
        events = payload["data"]
    elif isinstance(payload, dict):
        events = [payload]
    else:
        events = payload
    found: list[Moneyline] = []
    for event in events:
        for market in event.get("markets") or ():
            if market.get("sportsMarketType") != "moneyline":
                continue
            outcomes = [str(o).strip() for o in _json_list(market.get("outcomes"))]
            if len(outcomes) != 2 or {o.lower() for o in outcomes} == {"yes", "no"}:
                continue
            tokens = [str(t) for t in _json_list(market.get("clobTokenIds"))] + [None, None]
            title = (market.get("question") or event.get("title") or "").strip()
            detail = _TITLE_DETAIL.search(title)
            found.append(Moneyline(
                condition_id=market["conditionId"],
                event_slug=event.get("slug") or market.get("slug") or "",
                title=title,
                outcomes=(outcomes[0], outcomes[1]),
                tokens=(tokens[0], tokens[1]),
                weight_class=detail.group(1).strip() if detail else None,
                starts_at=_when(market.get("gameStartTime") or event.get("startTime")),
                best_bid=_number(market.get("bestBid")),
                best_ask=_number(market.get("bestAsk")),
                last_trade=_number(market.get("lastTradePrice")),
                volume=_number(market.get("volumeNum", market.get("volume"))),
                liquidity=_number(market.get("liquidityNum", market.get("liquidity"))),
                closed=bool(market.get("closed")),
                closed_at=_when(market.get("closedTime")),
                resolution=_resolution(market),
            ))
    return found


def has_more(payload: dict) -> bool:
    return bool(isinstance(payload, dict) and (payload.get("pagination") or {}).get("hasMore"))
