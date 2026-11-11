"""Fighter identity resolution across sources that only give us a name.

Sources disagree about spelling: diacritics ("Chris Gutiérrez" vs "Chris
Gutierrez"), suffixes ("Roque Conceição Jr."), punctuation and spacing. We
match on a normalised key and never guess beyond that — a name that matches
nobody is a new fighter, and a name that matches several is settled by the
bout's weight class or reported as ambiguous. Every link made here is stored
in ``fighter_xref`` so the decision is visible and reversible.
"""

from __future__ import annotations

import re
import sqlite3
import unicodedata
from dataclasses import dataclass

__all__ = ["name_key", "Match", "find_fighter", "backfill_name_keys"]

_SUFFIXES = {"jr", "sr", "ii", "iii", "iv"}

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
    candidates: int       # how many fighters share the normalised name
    ambiguous: bool       # True when several matched and weight class had to decide


def backfill_name_keys(conn: sqlite3.Connection) -> int:
    """Set ``fighters.name_key`` wherever it is missing; returns rows updated."""
    rows = conn.execute("SELECT fighter_id, name FROM fighters WHERE name_key IS NULL").fetchall()
    conn.executemany(
        "UPDATE fighters SET name_key = ? WHERE fighter_id = ?",
        [(name_key(name), fighter_id) for fighter_id, name in rows],
    )
    return len(rows)


def find_fighter(conn: sqlite3.Connection, name: str, *, weight_class: str | None = None) -> Match:
    """Find the fighter a bare name refers to, using weight class to break ties."""
    key = name_key(name)
    if not key:
        return Match(None, 0, False)
    backfill_name_keys(conn)
    rows = conn.execute(
        "SELECT fighter_id, weight_lb FROM fighters WHERE name_key = ? ORDER BY fighter_id", (key,)
    ).fetchall()
    if not rows:
        return Match(None, 0, False)
    if len(rows) == 1:
        return Match(rows[0][0], 1, False)
    limit = DIVISION_LB.get((weight_class or "").replace("Women's ", ""))

    def distance(row) -> float:
        if limit is None or row[1] is None:
            return float("inf")
        return abs(row[1] - limit)

    best = min(rows, key=lambda row: (distance(row), row[0]))
    return Match(best[0], len(rows), True)
