"""Fighter identity resolution across sources that only give us a name.

Sources disagree about spelling: diacritics ("Chris Gutiérrez" vs "Chris
Gutierrez"), suffixes ("Roque Conceição Jr."), punctuation and spacing. We
match on a normalised key and never guess beyond that — a name that matches
nobody is a new fighter, and a name that matches several is settled by the
bout's weight class or reported as ambiguous. Every link made here is stored
in ``fighter_xref`` so the decision is visible and reversible.
"""

from __future__ import annotations

import difflib
import re
import sqlite3
import unicodedata
from dataclasses import dataclass
from datetime import date, timedelta

__all__ = ["name_key", "Match", "find_fighter", "backfill_name_keys", "match_tier"]

_SUFFIXES = {"jr", "sr", "ii", "iii", "iv"}

# Loose matching only considers fighters whose last bout was within this window.
_RECENT_DAYS = 4 * 365
# Minimum first-name similarity for the transliteration tier (same last name required).
_FUZZY_FIRST_NAME = 0.85

# Upper weight limit of each division, for telling same-named fighters apart.
DIVISION_LB = {
    "Strawweight": 115, "Flyweight": 125, "Bantamweight": 135, "Featherweight": 145,
    "Lightweight": 155, "Welterweight": 170, "Middleweight": 185, "Light Heavyweight": 205,
    "Heavyweight": 265, "Super Heavyweight": 300,
}


def name_key(name: str) -> str:
    """Comparison key: ASCII-folded, lower-case, letters only, generational suffix dropped.

    'Roque Conceição Jr.' → 'roque conceicao';  "Sean O'Malley" → 'sean omalley'
    """
    folded = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode().lower()
    folded = folded.replace("'", "").replace("’", "")
    tokens = [t for t in re.split(r"[^a-z0-9]+", folded) if t]
    while len(tokens) > 1 and tokens[-1] in _SUFFIXES:
        tokens.pop()
    return " ".join(tokens)


@dataclass(frozen=True)
class Match:
    fighter_id: int | None
    method: str | None    # 'exact' | 'reordered' | 'subset' | 'fuzzy'; None when nothing matched
    candidates: int       # how many fighters fit at the tier that matched
    ambiguous: bool       # True when several fit and weight class had to decide


_NO_MATCH = Match(None, None, 0, False)


def backfill_name_keys(conn: sqlite3.Connection) -> int:
    """Set ``fighters.name_key`` wherever it is missing; returns rows updated."""
    rows = conn.execute("SELECT fighter_id, name FROM fighters WHERE name_key IS NULL").fetchall()
    conn.executemany(
        "UPDATE fighters SET name_key = ? WHERE fighter_id = ?",
        [(name_key(name), fighter_id) for fighter_id, name in rows],
    )
    return len(rows)


def _pick(rows: list[tuple[int, float | None]], weight_class: str | None, method: str) -> Match:
    """Choose among same-tier candidates (fighter_id, listed weight) by division."""
    if len(rows) == 1:
        return Match(rows[0][0], method, 1, False)
    limit = DIVISION_LB.get((weight_class or "").replace("Women's ", ""))

    def distance(row) -> float:
        if limit is None or row[1] is None:
            return float("inf")
        return abs(row[1] - limit)

    best = min(rows, key=lambda row: (distance(row), row[0]))
    return Match(best[0], method, len(rows), True)


def _last_bout(conn: sqlite3.Connection, fighter_id: int) -> str:
    """ISO date of a fighter's most recent booked bout ('9999' if none: a newcomer)."""
    row = conn.execute(
        """SELECT MAX(e.event_date) FROM fights b JOIN events e USING (event_id)
           WHERE b.fighter_a_id = ?1 OR b.fighter_b_id = ?1""",
        (fighter_id,),
    ).fetchone()
    return row[0] or "9999"


def _letters(key: str) -> str:
    return "".join(sorted(key.replace(" ", "")))


def _skeleton(text: str) -> str:
    """Consonant skeleton with repeats collapsed: transliterations differ mostly in vowels.

    'mehemmedeli' and 'mahammadali' both reduce to 'mhmdl'.
    """
    consonants = re.sub(r"[aeiouy ]", "", text)
    return re.sub(r"(.)\1+", r"\1", consonants)


def match_tier(key: str, other: str) -> str | None:
    """How two normalised names can be the same person's, strictest tier first.

    Returns 'exact', 'reordered', 'subset', 'fuzzy' (see :func:`find_fighter`)
    or None. Pure string logic: callers decide how much context a loose tier
    needs before it is believed.
    """
    if key == other:
        return "exact" if key else None
    mine, theirs = key.split(), other.split()
    if len(mine) < 2 or len(theirs) < 2:
        return None
    if _letters(key) == _letters(other):
        return "reordered"
    if mine[-1] != theirs[-1]:
        return None
    if len(mine) != len(theirs):
        short, long = sorted((mine, theirs), key=len)
        return "subset" if set(short) <= set(long) else None
    first, their_first = " ".join(mine[:-1]), " ".join(theirs[:-1])
    if _skeleton(first) == _skeleton(their_first):
        return "fuzzy"
    if min(len(first), len(their_first)) >= 3 and (
        first.startswith(their_first) or their_first.startswith(first)
    ):
        return "fuzzy"  # 'Cam' / 'Cameron'
    if difflib.SequenceMatcher(None, first, their_first).ratio() >= _FUZZY_FIRST_NAME:
        return "fuzzy"
    return None


def _near_division(weight: float | None, weight_class: str | None) -> bool:
    """Is a listed weight within about one division of the bout's weight class?"""
    limit = DIVISION_LB.get((weight_class or "").replace("Women's ", ""))
    if limit is None or weight is None:
        return True
    return abs(weight - limit) <= 0.16 * limit


def find_fighter(
    conn: sqlite3.Connection,
    name: str,
    *,
    weight_class: str | None = None,
    on: date | None = None,
    exclude_source: str | None = None,
) -> Match:
    """Find the fighter a bare name refers to.

    Tiers, strictest first; the first tier with any candidate decides:

    1. **exact** — normalised names are equal.
    2. **reordered** — same letters in a different arrangement, which is what
       family-name-first and spacing variants produce ('Park Jun-yong' /
       'JunYong Park').
    3. **subset** — same last name, and one side is the other plus extra given
       names ('Bruno Gustavo da Silva' / 'Bruno Silva', 'Carlos Diego
       Ferreira' / 'Diego Ferreira').
    4. **fuzzy** — same last name and a first name that is a short form of the
       other ('Cam' / 'Cameron') or differs only in its vowels or by a letter
       or two, the signature of a second transliteration ('Mehemmedeli
       Osmanli' / 'Mahammadali Osmanli').

    The loose tiers (2–4) only consider fighters who were recently active as
    of ``on`` and whose listed weight is near the bout's division, and tier 4
    must be unique. Callers should record ``Match.method`` so loose links can
    be audited.

    ``exclude_source`` drops fighters that source already identifies under
    some key: within one source, two keys are two different people.
    """
    key = name_key(name)
    if not key:
        return _NO_MATCH
    backfill_name_keys(conn)
    unclaimed = (
        "AND NOT EXISTS (SELECT 1 FROM fighter_xref x"
        " WHERE x.fighter_id = f.fighter_id AND x.source = :exclude)"
        if exclude_source is not None else ""
    )
    exact = conn.execute(
        f"""SELECT f.fighter_id, f.weight_lb FROM fighters f
            WHERE f.name_key = :key {unclaimed} ORDER BY f.fighter_id""",
        {"key": key, "exclude": exclude_source},
    ).fetchall()
    cutoff = (on or date.today()) - timedelta(days=_RECENT_DAYS)
    if exact:
        rows = [tuple(r) for r in exact]
        if len(rows) > 1 and on is not None:
            # A father and son, or two eras' worth of the same name: when a date
            # is given, only someone still active can be on that card.
            active = [r for r in rows if _last_bout(conn, r[0]) >= cutoff.isoformat()]
            if len(active) == 1:
                return Match(active[0][0], "exact", 1, False)
            rows = active or rows
        return _pick(rows, weight_class, "exact")

    if len(key.split()) < 2:
        return _NO_MATCH
    pool = conn.execute(
        f"""SELECT f.fighter_id, f.name_key, f.weight_lb
            FROM fighters f
            WHERE f.name_key IS NOT NULL {unclaimed}
              AND NOT EXISTS (SELECT 1 FROM fights b JOIN events e USING (event_id)
                              WHERE (b.fighter_a_id = f.fighter_id OR b.fighter_b_id = f.fighter_id)
                              GROUP BY 1 HAVING MAX(e.event_date) < :cutoff)
            ORDER BY f.fighter_id""",
        {"cutoff": cutoff.isoformat(), "exclude": exclude_source},
    ).fetchall()
    pool = [(fid, k, w) for fid, k, w in pool if _near_division(w, weight_class)]

    by_tier: dict[str, list[tuple[int, float | None]]] = {}
    for fighter_id, other, weight in pool:
        tier = match_tier(key, other)
        if tier is not None:
            by_tier.setdefault(tier, []).append((fighter_id, weight))
    for tier in ("reordered", "subset"):
        if tier in by_tier:
            return _pick(by_tier[tier], weight_class, tier)
    fuzzy = by_tier.get("fuzzy", [])
    if len(fuzzy) == 1:
        return Match(fuzzy[0][0], "fuzzy", 1, False)
    return _NO_MATCH
