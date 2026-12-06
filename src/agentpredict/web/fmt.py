"""Presentation helpers (Jinja filters). Units are converted here, at the edge."""

from __future__ import annotations

from datetime import date, datetime

__all__ = ["FILTERS", "pct", "gloss", "slug_division"]

_METHODS = {
    "KO/TKO": "KO/TKO", "SUB": "Submission", "U-DEC": "Decision (unanimous)",
    "S-DEC": "Decision (split)", "M-DEC": "Decision (majority)", "DOC": "Doctor stoppage",
    "DQ": "Disqualification", "OVERTURNED": "Overturned", "CNC": "Could not continue",
    "OTHER": "Other",
}
_SHORT_METHODS = {"U-DEC": "Dec (U)", "S-DEC": "Dec (S)", "M-DEC": "Dec (M)", "SUB": "Sub",
                  "DOC": "Doctor", "DQ": "DQ", "OVERTURNED": "Overturned", "CNC": "CNC"}


def pct(prob: float | None) -> str:
    """Whole percent, never 0% or 100% for an uncertain event."""
    if prob is None:
        return "–"
    return f"{min(99, max(1, round(prob * 100)))}%"


def gloss(prob: float | None) -> str:
    """Plain-language reading of a probability: 0.62 → 'about 3 in 5'."""
    if prob is None:
        return ""
    best = min(((abs(prob - n / d), n, d) for d in (2, 3, 4, 5, 10) for n in range(1, d)),
               key=lambda t: (round(t[0], 4), t[2]))
    if prob >= 0.95:
        return "a near certainty"
    if prob <= 0.05:
        return "a long shot"
    return f"about {best[1]} in {best[2]}"


def _as_date(value) -> date | None:
    if value is None or isinstance(value, date):
        return value
    return date.fromisoformat(str(value)[:10])


def long_date(value) -> str:
    d = _as_date(value)
    return f"{d:%A}, {d:%B} {d.day}, {d.year}" if d else ""


def short_date(value) -> str:
    d = _as_date(value)
    return f"{d:%b} {d.day}, {d.year}" if d else ""


def utc_time(value: str | None) -> str:
    """'2026-12-06T06:20:00Z' → 'Dec 6, 06:20 UTC'."""
    if not value:
        return ""
    t = datetime.fromisoformat(value.replace("Z", "+00:00"))
    return f"{t:%b} {t.day}, {t:%H:%M} UTC"


def height(inches: float | None) -> str:
    if inches is None:
        return "–"
    feet, rest = divmod(round(inches), 12)
    return f"{feet}′{rest}″"


def inches(value: float | None) -> str:
    return "–" if value is None else f"{value:g}″"


def clock(seconds: int | None) -> str:
    return "–" if seconds is None else f"{seconds // 60}:{seconds % 60:02d}"


def method(code: str | None) -> str:
    return _METHODS.get(code or "", code or "–")


def method_short(code: str | None) -> str:
    return _SHORT_METHODS.get(code or "", code or "–")


def rating(value: float | None) -> str:
    return "–" if value is None else f"{round(value):,}"


def signed(value: float | None, digits: int = 0) -> str:
    if value is None:
        return "–"
    return f"{value:+.{digits}f}".replace("-", "−")


def money(value: float | None) -> str:
    if value is None:
        return "–"
    if value >= 1_000_000:
        return f"${value / 1_000_000:.1f}M"
    if value >= 10_000:
        return f"${value / 1000:.0f}K"
    if value >= 1000:
        return f"${value / 1000:.1f}K"
    return f"${value:.0f}"


def age(born, on=None) -> str:
    born, on = _as_date(born), _as_date(on) or date.today()
    if born is None:
        return "–"
    return str(on.year - born.year - ((on.month, on.day) < (born.month, born.day)))


def slug_division(name: str) -> str:
    return name.lower().replace("'", "").replace(" ", "-")


FILTERS = {
    "pct": pct, "gloss": gloss, "long_date": long_date, "short_date": short_date,
    "utc_time": utc_time, "height": height, "inches": inches, "clock": clock,
    "method": method, "method_short": method_short, "rating": rating, "signed": signed,
    "money": money, "age": age, "slug_division": slug_division,
}
