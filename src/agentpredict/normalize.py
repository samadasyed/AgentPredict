"""Pure parsers that turn source-formatted strings into typed values.

UFC statistics reach us in a handful of human-oriented formats ("11 of 25",
"5' 11\\"", "3 Rnd (5-5-5)", "UFC Interim Heavyweight Title Bout"). These
functions are the single place those formats are interpreted, whichever source
delivered them. Each returns ``None`` for the source's "unknown" markers
("--", "---", empty) and raises ``ValueError`` on anything unrecognised, so a
format change upstream fails loudly instead of silently corrupting data.
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass
from datetime import date, datetime

__all__ = [
    "is_missing",
    "parse_of",
    "parse_clock",
    "parse_height_in",
    "parse_reach_in",
    "parse_weight_lb",
    "parse_date",
    "parse_stance",
    "BoutLabel",
    "parse_bout_label",
    "normalize_method",
    "TimeFormat",
    "parse_time_format",
    "fight_duration_s",
    "slugify",
]

_MISSING = {"", "--", "---", "n/a"}


def is_missing(value: str | None) -> bool:
    return value is None or value.strip().lower() in _MISSING


def parse_of(value: str | None) -> tuple[int, int] | None:
    """'11 of 25' → (11, 25)."""
    if is_missing(value):
        return None
    match = re.fullmatch(r"\s*(\d+)\s+of\s+(\d+)\s*", value)
    if not match:
        raise ValueError(f"not an 'X of Y' value: {value!r}")
    landed, attempted = int(match.group(1)), int(match.group(2))
    if landed > attempted:
        raise ValueError(f"landed exceeds attempted: {value!r}")
    return landed, attempted


def parse_clock(value: str | None) -> int | None:
    """'4:58' → 298 seconds."""
    if is_missing(value):
        return None
    match = re.fullmatch(r"\s*(\d+):([0-5]\d)\s*", value)
    if not match:
        raise ValueError(f"not a M:SS clock value: {value!r}")
    return int(match.group(1)) * 60 + int(match.group(2))


def parse_height_in(value: str | None) -> float | None:
    """5' 11" → 71.0 inches."""
    if is_missing(value):
        return None
    match = re.fullmatch(r"\s*(\d)'\s*(\d{1,2})\"?\s*", value)
    if not match:
        raise ValueError(f"not a feet-and-inches height: {value!r}")
    return float(int(match.group(1)) * 12 + int(match.group(2)))


def parse_reach_in(value: str | None) -> float | None:
    """72" → 72.0 inches."""
    if is_missing(value):
        return None
    match = re.fullmatch(r"\s*(\d{2,3}(?:\.\d+)?)\"?\s*", value)
    if not match:
        raise ValueError(f"not a reach in inches: {value!r}")
    return float(match.group(1))


def parse_weight_lb(value: str | None) -> float | None:
    """'155 lbs.' → 155.0."""
    if is_missing(value):
        return None
    match = re.fullmatch(r"\s*(\d{2,3}(?:\.\d+)?)\s*lbs?\.?\s*", value)
    if not match:
        raise ValueError(f"not a weight in pounds: {value!r}")
    return float(match.group(1))


_DATE_FORMATS = ("%b %d, %Y", "%B %d, %Y", "%Y-%m-%d")


def parse_date(value: str | None) -> date | None:
    """'Jul 13, 1978', 'November 21, 2026', or ISO → date."""
    if is_missing(value):
        return None
    text = " ".join(value.split())
    for fmt in _DATE_FORMATS:
        try:
            return datetime.strptime(text, fmt).date()
        except ValueError:
            continue
    raise ValueError(f"unrecognised date: {value!r}")


_STANCES = {"orthodox": "Orthodox", "southpaw": "Southpaw", "switch": "Switch",
            "open stance": "Open Stance", "sideways": "Sideways"}


def parse_stance(value: str | None) -> str | None:
    if is_missing(value):
        return None
    try:
        return _STANCES[value.strip().lower()]
    except KeyError:
        raise ValueError(f"unknown stance: {value!r}") from None


# ── bout description ─────────────────────────────────────────────────────────

# Longest names first so 'Light Heavyweight' is not read as 'Heavyweight'.
_DIVISIONS = (
    "Super Heavyweight", "Light Heavyweight", "Heavyweight", "Middleweight", "Welterweight",
    "Lightweight", "Featherweight", "Bantamweight", "Flyweight", "Strawweight", "Atomweight",
    "Catch Weight", "Open Weight",
)


@dataclass(frozen=True)
class BoutLabel:
    weight_class: str | None  # e.g. 'Lightweight', "Women's Strawweight", 'Catch Weight'
    gender: str               # 'M' | 'F'
    is_title_fight: bool
    is_interim_title: bool
    is_tournament: bool


def parse_bout_label(label: str) -> BoutLabel:
    """Interpret a bout description such as 'UFC Interim Heavyweight Title Bout'.

    Early-era tournament finals ('UFC 5 Tournament Title Bout') are flagged as
    tournaments, not championship fights. A label with no recognisable
    division (those same early tournaments) yields ``weight_class=None``.
    """
    text = " ".join(label.split())
    lowered = text.lower()
    gender = "F" if "women" in lowered else "M"
    division = next((d for d in _DIVISIONS if d.lower() in lowered), None)
    if division and gender == "F":
        division = f"Women's {division}"
    is_tournament = "tournament" in lowered
    is_title = ("title" in lowered or "championship" in lowered) and not is_tournament
    return BoutLabel(
        weight_class=division,
        gender=gender,
        is_title_fight=is_title,
        is_interim_title=is_title and "interim" in lowered,
        is_tournament=is_tournament,
    )


_METHODS = {
    "ko/tko": "KO/TKO",
    "submission": "SUB",
    "decision - unanimous": "U-DEC",
    "decision - split": "S-DEC",
    "decision - majority": "M-DEC",
    "tko - doctor's stoppage": "DOC",
    "dq": "DQ",
    "overturned": "OVERTURNED",
    "could not continue": "CNC",
    "other": "OTHER",
}


def normalize_method(value: str | None) -> str | None:
    if is_missing(value):
        return None
    try:
        return _METHODS[" ".join(value.split()).lower()]
    except KeyError:
        raise ValueError(f"unknown method of victory: {value!r}") from None


# ── time format and duration ─────────────────────────────────────────────────


@dataclass(frozen=True)
class TimeFormat:
    scheduled_rounds: int | None        # None for 'No Time Limit'
    round_lengths_s: tuple[int, ...]    # empty for 'No Time Limit'


def parse_time_format(value: str | None) -> TimeFormat | None:
    """'3 Rnd (5-5-5)' → 3 rounds of 300 s; '1 Rnd + 2OT (15-3-3)' → (900, 180, 180)."""
    if is_missing(value):
        return None
    text = " ".join(value.split())
    if text.lower() == "no time limit":
        return TimeFormat(None, ())
    match = re.fullmatch(r"\d+ Rnd(?: \+ \d*OT)? \(([\d-]+)\)", text)
    if not match:
        raise ValueError(f"unrecognised time format: {value!r}")
    lengths = tuple(int(part) * 60 for part in match.group(1).split("-"))
    return TimeFormat(len(lengths), lengths)


def fight_duration_s(end_round: int, end_time_s: int, fmt: TimeFormat | None) -> int:
    """Total elapsed fight time: completed rounds plus time into the final round."""
    if end_round < 1:
        raise ValueError(f"end_round must be >= 1: {end_round}")
    if fmt is None or not fmt.round_lengths_s:
        if end_round != 1:
            raise ValueError("a bout without a round structure can only end in round 1")
        return end_time_s
    if end_round > len(fmt.round_lengths_s):
        raise ValueError(f"ended in round {end_round} of a {len(fmt.round_lengths_s)}-round format")
    if end_time_s > fmt.round_lengths_s[end_round - 1]:
        raise ValueError(f"end time {end_time_s}s exceeds the round length")
    return sum(fmt.round_lengths_s[: end_round - 1]) + end_time_s


def slugify(text: str) -> str:
    """URL-safe lowercase slug: 'José Aldo Jr.' → 'jose-aldo-jr'."""
    ascii_text = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode()
    slug = re.sub(r"[^a-z0-9]+", "-", ascii_text.lower().replace("'", "")).strip("-")
    if not slug:
        raise ValueError(f"cannot build a slug from {text!r}")
    return slug
