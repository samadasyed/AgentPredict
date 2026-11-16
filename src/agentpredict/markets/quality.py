"""When is a quoted price a market probability?

An exchange price needs no de-vigging, but a thin book's midpoint is just the
gap between two stale resting orders. A week out, UFC undercard books on
Polymarket were up to 0.34 wide with under $100 traded
(docs/research/data-sources-odds-schedule-news.md §3.3). We call a snapshot a
market probability only when the spread is tight *and* real money has traded;
anything else is shown, if at all, flagged as indicative.
"""

from __future__ import annotations

from dataclasses import dataclass

__all__ = ["Quote", "assess", "MAX_SPREAD", "MIN_VOLUME_USD"]

MAX_SPREAD = 0.04
MIN_VOLUME_USD = 1000.0


@dataclass(frozen=True)
class Quote:
    mid: float | None        # midpoint for outcome 0; None when the book is one-sided
    spread: float | None
    firm: bool               # good enough to grade as "the market's forecast"
    reason: str | None       # why not firm: 'one-sided' | 'wide' | 'thin'


def assess(best_bid: float | None, best_ask: float | None, volume: float | None, *,
           max_spread: float = MAX_SPREAD, min_volume: float = MIN_VOLUME_USD) -> Quote:
    if best_bid is None or best_ask is None or not 0 < best_bid <= best_ask < 1:
        return Quote(None, None, False, "one-sided")
    spread = round(best_ask - best_bid, 6)
    mid = round((best_bid + best_ask) / 2, 6)
    if spread > max_spread + 1e-9:
        return Quote(mid, spread, False, "wide")
    if (volume or 0.0) < min_volume:
        return Quote(mid, spread, False, "thin")
    return Quote(mid, spread, True, None)
