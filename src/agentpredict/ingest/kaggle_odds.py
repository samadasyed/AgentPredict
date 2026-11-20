"""Historical moneylines from the Kaggle "Ultimate UFC Dataset" (mdabbert).

The file is one row per fight with red/blue American moneylines (closing-range
prices compiled from bestfightodds.com; CC BY 4.0). Only four things are read
from it: the two names, the date, and the two prices. Its pre-computed fighter
statistics are known to include future fights and are never touched.

Joining to our fights is by event date (the file uses US local dates, so a
one-day tolerance is allowed) and normalised fighter names, in either order:

* ``exact``    — both normalised names equal ours.
* ``fuzzy``    — both names are close spellings (transliteration, a dropped
                 middle name, a nickname in the file).
* ``one-name`` — one name matches and the other does not (a married name, a
                 ring name); a fighter has one bout per card, so the bout is
                 still unambiguous.

Anything else is reported, not guessed. The file's ``Winner`` column is used
only as a cross-check on the join, never as data.
"""

from __future__ import annotations

import csv
import sqlite3
from dataclasses import dataclass, field
from datetime import date, timedelta
from difflib import SequenceMatcher
from pathlib import Path

from agentpredict import odds as odds_math
from agentpredict.normalize import slugify

__all__ = ["SOURCE", "LICENCE", "OddsRow", "MatchReport", "read", "match", "load"]

SOURCE = "kaggle:mdabbert/ultimate-ufc-dataset"
LICENCE = "CC BY 4.0"
_FUZZY_BOTH = 0.82      # both names must be at least this similar for a 'fuzzy' join
_ONE_NAME = 0.9         # ... or one name this similar, whatever the other looks like
_DATE_TOLERANCE_DAYS = 1

# The file's spelling → ours, for fighters the file lists under a former or
# ring name in bouts where the opponent's name also differs (so no rule above
# can anchor the join). Keys and values are normalised names.
_ALIASES = {
    "cris-cyborg": "cristiane-justino",
    "tecia-torres": "tecia-pennington",
    "joanne-calderwood": "joanne-wood",
    "katlyn-chookagian": "katlyn-cerminara",
    "ariane-lipski": "ariane-da-silva",
    "yana-kunitskaya": "yana-santos",
    "brianna-van-buren": "brianna-fortino",
    "heili-alateng": "alatengheili",
}


@dataclass(frozen=True)
class OddsRow:
    line: int               # 1-based line number in the file, for the report
    red: str
    blue: str
    day: date
    red_odds: float
    blue_odds: float
    winner: str             # 'Red' | 'Blue' | other; cross-check only


@dataclass
class MatchReport:
    rows: int = 0
    missing_odds: int = 0
    invalid_odds: int = 0
    matched: dict[str, int] = field(default_factory=dict)        # rule → count
    unmatched: list[dict] = field(default_factory=list)
    duplicate_fight: list[dict] = field(default_factory=list)
    winner_disagrees: list[dict] = field(default_factory=list)

    @property
    def n_matched(self) -> int:
        return sum(self.matched.values())

    def summary(self) -> dict:
        priced = self.rows - self.missing_odds - self.invalid_odds
        return {
            "rows": self.rows,
            "missing_odds": self.missing_odds,
            "invalid_odds": self.invalid_odds,
            "priced_rows": priced,
            "matched": self.n_matched,
            "match_rate_of_priced": round(self.n_matched / priced, 4) if priced else None,
            "matched_by_rule": dict(sorted(self.matched.items())),
            "unmatched": len(self.unmatched),
            "duplicate_fight": len(self.duplicate_fight),
            "winner_disagrees": len(self.winner_disagrees),
        }


def _valid_american(value: float) -> bool:
    return value <= -100 or value >= 100


def read(path: Path | str, report: MatchReport | None = None) -> list[OddsRow]:
    """Rows that carry two usable prices; the rest are counted in ``report``."""
    report = report if report is not None else MatchReport()
    out = []
    with open(path, newline="", encoding="utf-8") as handle:
        for line, raw in enumerate(csv.DictReader(handle), start=2):
            report.rows += 1
            red_text, blue_text = raw["R_odds"].strip(), raw["B_odds"].strip()
            if not red_text or not blue_text:
                report.missing_odds += 1
                continue
            red_odds, blue_odds = float(red_text), float(blue_text)
            if not (_valid_american(red_odds) and _valid_american(blue_odds)):
                report.invalid_odds += 1
                continue
            out.append(OddsRow(line, raw["R_fighter"].strip(), raw["B_fighter"].strip(),
                               date.fromisoformat(raw["date"].strip()), red_odds, blue_odds,
                               raw["Winner"].strip()))
    return out


def _key(name: str) -> str:
    key = slugify(name)
    return _ALIASES.get(key, key)


def _similarity(a: str, b: str) -> float:
    """Similarity of two normalised names, tolerant of dropped or reordered tokens."""
    if a == b:
        return 1.0
    ta, tb = set(a.split("-")), set(b.split("-"))
    if ta == tb:  # same tokens, different order
        return 0.95
    if min(len(ta), len(tb)) >= 2 and (ta <= tb or tb <= ta):  # a dropped middle name
        return 0.9
    return SequenceMatcher(None, a, b).ratio()


def _fight_index(conn: sqlite3.Connection) -> dict[date, list[tuple]]:
    index: dict[date, list[tuple]] = {}
    for row in conn.execute(
        """SELECT f.fight_id, e.event_date, fa.name, fb.name, f.outcome
           FROM fights f
           JOIN events e USING (event_id)
           JOIN fighters fa ON fa.fighter_id = f.fighter_a_id
           JOIN fighters fb ON fb.fighter_id = f.fighter_b_id
           WHERE f.status = 'completed'"""
    ):
        index.setdefault(date.fromisoformat(row[1]), []).append(
            (row[0], _key(row[2]), _key(row[3]), row[4]))
    return index


def _best_match(row: OddsRow, candidates: list[tuple]) -> tuple[tuple, bool, str] | None:
    """(fight, swapped, rule) for the single best candidate, or None.

    ``swapped`` is True when the file's red fighter is our fighter B.
    """
    red, blue = _key(row.red), _key(row.blue)
    scored = []
    for fight in candidates:
        _, a, b, _ = fight
        for swapped, (x, y) in ((False, (a, b)), (True, (b, a))):
            s_red, s_blue = _similarity(red, x), _similarity(blue, y)
            if s_red == 1.0 and s_blue == 1.0:
                rule = "exact"
            elif min(s_red, s_blue) >= _FUZZY_BOTH:
                rule = "fuzzy"
            elif max(s_red, s_blue) >= _ONE_NAME:
                rule = "one-name"
            else:
                continue
            scored.append((s_red + s_blue, fight, swapped, rule))
    if not scored:
        return None
    scored.sort(key=lambda item: -item[0])
    if len(scored) > 1 and scored[0][0] == scored[1][0] and scored[0][1][0] != scored[1][1][0]:
        return None  # two different fights fit equally well: refuse to guess
    _, fight, swapped, rule = scored[0]
    return fight, swapped, rule


def match(conn: sqlite3.Connection, rows: list[OddsRow],
          report: MatchReport | None = None) -> list[tuple]:
    """Join file rows to our fights.

    Returns tuples ready for insertion:
    ``(fight_id, odds_a, odds_b, source_date, source_name_a, source_name_b, rule)``.
    """
    report = report if report is not None else MatchReport()
    index = _fight_index(conn)
    joined: dict[int, tuple] = {}
    for row in rows:
        found = None
        # Same day first; only then look a day either side.
        for offsets in ((0,), tuple(o for d in range(1, _DATE_TOLERANCE_DAYS + 1) for o in (-d, d))):
            candidates = [f for o in offsets for f in index.get(row.day + timedelta(days=o), [])]
            found = _best_match(row, candidates)
            if found:
                break
        if not found:
            report.unmatched.append({"line": row.line, "date": row.day.isoformat(),
                                     "red": row.red, "blue": row.blue})
            continue
        (fight_id, _, _, outcome), swapped, rule = found
        if fight_id in joined:
            report.duplicate_fight.append({"line": row.line, "fight_id": fight_id,
                                           "red": row.red, "blue": row.blue})
            continue
        odds_a, odds_b = (row.blue_odds, row.red_odds) if swapped else (row.red_odds, row.blue_odds)
        name_a, name_b = (row.blue, row.red) if swapped else (row.red, row.blue)
        joined[fight_id] = (fight_id, odds_a, odds_b, row.day.isoformat(), name_a, name_b, rule)
        report.matched[rule] = report.matched.get(rule, 0) + 1
        file_winner = {"Red": "b" if swapped else "a", "Blue": "a" if swapped else "b"}.get(row.winner)
        if file_winner and outcome in ("a", "b") and file_winner != outcome:
            report.winner_disagrees.append({"line": row.line, "fight_id": fight_id,
                                            "red": row.red, "blue": row.blue, "rule": rule})
    return list(joined.values())


def load(conn: sqlite3.Connection, path: Path | str) -> MatchReport:
    """Read, match, and upsert. Re-running with the same file changes nothing."""
    report = MatchReport()
    joined = match(conn, read(path, report), report)
    with conn:
        conn.executemany(
            """INSERT INTO historical_moneylines
                   (fight_id, source, price_kind, odds_a, odds_b, source_date,
                    source_name_a, source_name_b, match_rule, licence)
               VALUES (?, ?, 'close', ?, ?, ?, ?, ?, ?, ?)
               ON CONFLICT (fight_id, source) DO UPDATE SET
                   odds_a = excluded.odds_a, odds_b = excluded.odds_b,
                   source_date = excluded.source_date,
                   source_name_a = excluded.source_name_a,
                   source_name_b = excluded.source_name_b,
                   match_rule = excluded.match_rule, licence = excluded.licence,
                   loaded_at = excluded.loaded_at
               WHERE (odds_a, odds_b, source_date, source_name_a, source_name_b, match_rule)
                  IS NOT (excluded.odds_a, excluded.odds_b, excluded.source_date,
                          excluded.source_name_a, excluded.source_name_b, excluded.match_rule)""",
            [(f, SOURCE, oa, ob, d, na, nb, rule, LICENCE) for f, oa, ob, d, na, nb, rule in joined],
        )
    return report


# ── reading the market baseline back ─────────────────────────────────────────

# A two-way book should sum to a little over 1. Rows outside this band are
# data errors (one side mistyped) and are excluded from the market baseline.
MIN_BOOKSUM, MAX_BOOKSUM = 1.0, 1.12


def market_probabilities(conn: sqlite3.Connection, *, method: str = "power",
                         source: str = SOURCE) -> dict[int, float]:
    """De-vigged P(fighter A wins) per fight for rows with a plausible book sum."""
    out = {}
    for fight_id, odds_a, odds_b in conn.execute(
        "SELECT fight_id, odds_a, odds_b FROM historical_moneylines WHERE source = ?", (source,)
    ):
        qa, qb = odds_math.american_to_implied(odds_a), odds_math.american_to_implied(odds_b)
        if not MIN_BOOKSUM <= qa + qb <= MAX_BOOKSUM:
            continue
        out[fight_id] = odds_math.devig(qa, qb, method)[0]
    return out
