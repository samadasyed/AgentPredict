"""Betting-odds arithmetic: format conversion and removing the bookmaker margin.

A sportsbook's two prices imply probabilities that sum to more than 1; the
excess is the margin ("vig", "overround"). To use the market as a forecasting
baseline we need the margin-free probabilities. Three standard methods are
implemented for a two-outcome market:

* ``proportional`` — divide each implied probability by their sum. Simple and
  the common default, but it assumes the margin is spread in proportion to
  price, which over-states longshots when a favourite–longshot bias exists.
* ``power`` — find k such that p1**k + p2**k == 1.
* ``shin`` — Shin's (1993) model, in which the margin protects the bookmaker
  against a fraction z of insider money; it shades longshots more than
  favourites and is usually the best-calibrated choice for two-way markets.

All functions are pure and validated; nothing here touches I/O.
"""

from __future__ import annotations

import math
from collections.abc import Callable

__all__ = [
    "american_to_decimal",
    "american_to_implied",
    "decimal_to_implied",
    "implied_to_american",
    "overround",
    "devig",
    "devig_proportional",
    "devig_power",
    "devig_shin",
]


def american_to_decimal(american: float) -> float:
    """-150 → 1.6667, +130 → 2.30."""
    if american == 0 or -100 < american < 100:
        raise ValueError(f"invalid American odds: {american}")
    return 1 + (american / 100 if american > 0 else 100 / -american)


def decimal_to_implied(decimal: float) -> float:
    if decimal <= 1:
        raise ValueError(f"decimal odds must exceed 1: {decimal}")
    return 1 / decimal


def american_to_implied(american: float) -> float:
    """Raw implied probability (still includes the margin)."""
    return decimal_to_implied(american_to_decimal(american))


def implied_to_american(probability: float) -> int:
    """Fair American price for a probability, rounded to the nearest integer."""
    if not 0 < probability < 1:
        raise ValueError(f"probability must be in (0, 1): {probability}")
    if probability >= 0.5:
        return round(-100 * probability / (1 - probability))
    return round(100 * (1 - probability) / probability)


def overround(p1: float, p2: float) -> float:
    """The bookmaker margin: how far the implied probabilities exceed 1."""
    return p1 + p2 - 1


def _validate(p1: float, p2: float) -> None:
    if not (0 < p1 < 1 and 0 < p2 < 1):
        raise ValueError(f"implied probabilities must be in (0, 1): {p1}, {p2}")


def devig_proportional(p1: float, p2: float) -> tuple[float, float]:
    _validate(p1, p2)
    total = p1 + p2
    return p1 / total, p2 / total


def devig_power(p1: float, p2: float) -> tuple[float, float]:
    _validate(p1, p2)
    if p1 + p2 <= 1:  # no margin to remove (or an arbitrage): just normalise
        return devig_proportional(p1, p2)
    # p1**k + p2**k is strictly decreasing in k and equals p1 + p2 > 1 at k = 1.
    k = _bisect(lambda k: p1**k + p2**k - 1, 1.0, 64.0)
    a, b = p1**k, p2**k
    return a / (a + b), b / (a + b)


def devig_shin(p1: float, p2: float) -> tuple[float, float]:
    _validate(p1, p2)
    total = p1 + p2
    if total <= 1:
        return devig_proportional(p1, p2)

    def fair(p: float, z: float) -> float:
        return (math.sqrt(z * z + 4 * (1 - z) * p * p / total) - z) / (2 * (1 - z))

    # The fair probabilities sum to more than 1 at z = 0 and fall as z grows.
    z = _bisect(lambda z: fair(p1, z) + fair(p2, z) - 1, 0.0, 0.999)
    a, b = fair(p1, z), fair(p2, z)
    return a / (a + b), b / (a + b)


_METHODS: dict[str, Callable[[float, float], tuple[float, float]]] = {
    "proportional": devig_proportional,
    "power": devig_power,
    "shin": devig_shin,
}


def devig(p1: float, p2: float, method: str = "shin") -> tuple[float, float]:
    """Margin-free probabilities for a two-outcome market."""
    try:
        return _METHODS[method](p1, p2)
    except KeyError:
        raise ValueError(f"unknown devig method {method!r}; choose from {sorted(_METHODS)}") from None


def _bisect(f: Callable[[float], float], lo: float, hi: float, iterations: int = 80) -> float:
    """Root of a function that is positive at ``lo`` and negative at ``hi``."""
    for _ in range(iterations):
        mid = (lo + hi) / 2
        if f(mid) > 0:
            lo = mid
        else:
            hi = mid
    return (lo + hi) / 2
