"""Adapter for bulk CSV dumps in the UFCStats layout.

Reads the six-file layout used by public UFCStats mirrors
(``ufc_event_details.csv``, ``ufc_fight_results.csv``, ``ufc_fight_stats.csv``,
``ufc_fighter_tott.csv``, ``ufc_fighter_details.csv``) and yields ingestion
records. It exists to bootstrap a database quickly and to cross-check other
sources; it is not the long-term system of record, because this layout
identifies the fighters in a bout **by name only**. Names are resolved to
fighter ids here, with two documented compromises:

* a name shared by several fighters is disambiguated by listed weight versus
  the bout's division — a heuristic, so every such bout is reported;
* a bout name absent from the fighter file gets a placeholder fighter keyed by
  name (``name:<slug>``), also reported.

Everything questionable is returned in :class:`CsvIssues` rather than dropped
silently.
"""

from __future__ import annotations

import csv
from collections import defaultdict
from collections.abc import Iterator
from dataclasses import dataclass, field
from pathlib import Path

from agentpredict import normalize as n
from agentpredict.ingest.records import EventRecord, FighterRecord, FightRecord, RoundStats

SOURCE = "ufcstats"

_OUTCOMES = {"W/L": "a", "L/W": "b", "D/D": "draw", "NC/NC": "nc"}

# Upper weight limit of each division, for telling same-named fighters apart.
_DIVISION_LB = {
    "Strawweight": 115, "Flyweight": 125, "Bantamweight": 135, "Featherweight": 145,
    "Lightweight": 155, "Welterweight": 170, "Middleweight": 185, "Light Heavyweight": 205,
    "Heavyweight": 265, "Super Heavyweight": 300,
}


@dataclass
class CsvIssues:
    """What the adapter could not take at face value."""

    dropped_fights: list[str] = field(default_factory=list)
    ambiguous_names: list[str] = field(default_factory=list)
    placeholder_fighters: list[str] = field(default_factory=list)
    stats_skipped: list[str] = field(default_factory=list)

    def summary(self) -> dict[str, int]:
        return {name: len(getattr(self, name)) for name in self.__dataclass_fields__}


@dataclass
class CsvDataset:
    fighters: list[FighterRecord]
    events: list[EventRecord]
    fights: list[FightRecord]
    issues: CsvIssues


def _rows(path: Path) -> Iterator[dict[str, str]]:
    with path.open(newline="", encoding="utf-8") as fh:
        for row in csv.DictReader(fh):
            yield {k.strip(): (v or "").strip() for k, v in row.items()}


def _key(url: str) -> str:
    """'http://ufcstats.com/fight-details/7de3df8199eafe71' → '7de3df8199eafe71'."""
    key = url.rstrip("/").rsplit("/", 1)[-1]
    if not key:
        raise ValueError(f"cannot extract an id from URL {url!r}")
    return key


def _clean(text: str) -> str:
    return " ".join(text.split())


def read(directory: Path | str) -> CsvDataset:
    directory = Path(directory)
    issues = CsvIssues()

    # ── fighters ─────────────────────────────────────────────────────────────
    nicknames = {
        _key(r["URL"]): r["NICKNAME"] or None for r in _rows(directory / "ufc_fighter_details.csv")
    }
    all_fighters: dict[str, FighterRecord] = {}
    by_name: dict[str, list[str]] = defaultdict(list)
    for r in _rows(directory / "ufc_fighter_tott.csv"):
        key = _key(r["URL"])
        record = FighterRecord(
            source=SOURCE, key=key, name=_clean(r["FIGHTER"]), nickname=nicknames.get(key),
            date_of_birth=n.parse_date(r["DOB"]), height_in=n.parse_height_in(r["HEIGHT"]),
            reach_in=n.parse_reach_in(r["REACH"]), weight_lb=n.parse_weight_lb(r["WEIGHT"]),
            stance=n.parse_stance(r["STANCE"]),
        )
        all_fighters[key] = record
        by_name[record.name].append(key)

    def fighter_key(name: str, bout_label: str, context: str) -> str:
        candidates = by_name.get(name, [])
        if len(candidates) == 1:
            return candidates[0]
        if not candidates:
            key = f"name:{n.slugify(name)}"
            if key not in all_fighters:
                all_fighters[key] = FighterRecord(source=SOURCE, key=key, name=name)
                issues.placeholder_fighters.append(name)
            return key
        division = (n.parse_bout_label(bout_label).weight_class or "").replace("Women's ", "")
        limit = _DIVISION_LB.get(division)

        def distance(key: str) -> float:
            weight = all_fighters[key].weight_lb
            if limit is None or weight is None:
                return float("inf")
            return abs(weight - limit)

        ranked = sorted(candidates, key=lambda k: (distance(k), k))
        issues.ambiguous_names.append(f"{name} in {context} → {ranked[0]}")
        return ranked[0]

    # ── events ───────────────────────────────────────────────────────────────
    events: dict[str, EventRecord] = {}
    event_key_by_name: dict[str, str] = {}
    for r in _rows(directory / "ufc_event_details.csv"):
        record = EventRecord(
            source=SOURCE, key=_key(r["URL"]), name=_clean(r["EVENT"]),
            event_date=n.parse_date(r["DATE"]), location=_clean(r["LOCATION"]) or None,
        )
        events[record.key] = record
        event_key_by_name[record.name] = record.key

    # ── round statistics, grouped by the (event name, bout name) the file uses ─
    stat_rows: dict[tuple[str, str], list[dict[str, str]]] = defaultdict(list)
    for r in _rows(directory / "ufc_fight_stats.csv"):
        if r["FIGHTER"]:
            stat_rows[(_clean(r["EVENT"]), _clean(r["BOUT"]))].append(r)

    # ── fights ───────────────────────────────────────────────────────────────
    # A renamed event leaves stale duplicate rows behind under its old name;
    # keep one row per fight id, preferring the row whose event still exists.
    result_rows: dict[str, dict[str, str]] = {}
    for r in _rows(directory / "ufc_fight_results.csv"):
        key = _key(r["URL"])
        known_event = _clean(r["EVENT"]) in event_key_by_name
        if key not in result_rows or (known_event and
                                      _clean(result_rows[key]["EVENT"]) not in event_key_by_name):
            result_rows[key] = r

    bout_name_counts: dict[tuple[str, str], int] = defaultdict(int)
    for r in result_rows.values():
        bout_name_counts[(_clean(r["EVENT"]), _clean(r["BOUT"]))] += 1

    fights: list[FightRecord] = []
    position_in_event: dict[str, int] = defaultdict(int)
    used_fighters: set[str] = set()
    for key, r in result_rows.items():  # file order: newest event first, main event first
        event_name, bout = _clean(r["EVENT"]), _clean(r["BOUT"])
        context = f"{event_name} / {bout}"
        event_key = event_key_by_name.get(event_name)
        if event_key is None:
            issues.dropped_fights.append(f"{context}: event not in the event file")
            continue
        names = bout.split(" vs. ")
        if len(names) != 2:
            issues.dropped_fights.append(f"{context}: cannot split the bout into two names")
            continue
        a_key = fighter_key(names[0], r["WEIGHTCLASS"], context)
        b_key = fighter_key(names[1], r["WEIGHTCLASS"], context)
        if a_key == b_key:
            issues.dropped_fights.append(f"{context}: both names resolve to one fighter")
            continue
        used_fighters.update((a_key, b_key))
        position_in_event[event_key] += 1

        round_stats: tuple[RoundStats, ...] = ()
        if bout_name_counts[(event_name, bout)] > 1:
            issues.stats_skipped.append(f"{context}: two bouts share this name; stats ambiguous")
        else:
            try:
                round_stats = _round_stats(stat_rows.get((event_name, bout), []),
                                           {names[0]: a_key, names[1]: b_key})
            except ValueError as exc:
                issues.stats_skipped.append(f"{context}: {exc}")

        fights.append(FightRecord(
            source=SOURCE, key=key, event_key=event_key, fighter_a_key=a_key, fighter_b_key=b_key,
            card_position=position_in_event[event_key], bout_label=_clean(r["WEIGHTCLASS"]) or None,
            time_format=r["TIME FORMAT"] or None, outcome=_OUTCOMES[r["OUTCOME"]],
            method=n.normalize_method(r["METHOD"]), method_detail=_clean(r["DETAILS"]) or None,
            end_round=int(r["ROUND"]), end_time_s=n.parse_clock(r["TIME"]),
            referee=_clean(r["REFEREE"]) or None, round_stats=round_stats,
        ))

    fighters = [all_fighters[k] for k in sorted(used_fighters)]
    return CsvDataset(fighters, list(events.values()), fights, issues)


def _int(value: str) -> int:
    return int(float(value))


def _round_stats(rows: list[dict[str, str]], key_by_name: dict[str, str]) -> tuple[RoundStats, ...]:
    out, seen = [], set()
    for r in rows:
        name = _clean(r["FIGHTER"])
        if name not in key_by_name:
            raise ValueError(f"stats row for {name!r}, who is not in the bout name")
        rnd = int(r["ROUND"].removeprefix("Round "))
        if (name, rnd) in seen:
            raise ValueError(f"duplicate stats row for {name!r} round {rnd}")
        seen.add((name, rnd))
        pairs = {col: n.parse_of(r[col]) for col in
                 ("SIG.STR.", "TOTAL STR.", "TD", "HEAD", "BODY", "LEG", "DISTANCE", "CLINCH", "GROUND")}
        if any(v is None for v in pairs.values()):
            raise ValueError(f"incomplete stats row for {name!r} round {rnd}")
        out.append(RoundStats(
            fighter_key=key_by_name[name], round=rnd, knockdowns=_int(r["KD"]),
            sig_landed=pairs["SIG.STR."][0], sig_attempted=pairs["SIG.STR."][1],
            total_landed=pairs["TOTAL STR."][0], total_attempted=pairs["TOTAL STR."][1],
            td_landed=pairs["TD"][0], td_attempted=pairs["TD"][1],
            sub_attempts=_int(r["SUB.ATT"]), reversals=_int(r["REV."]),
            control_s=n.parse_clock(r["CTRL"]),
            head_landed=pairs["HEAD"][0], head_attempted=pairs["HEAD"][1],
            body_landed=pairs["BODY"][0], body_attempted=pairs["BODY"][1],
            leg_landed=pairs["LEG"][0], leg_attempted=pairs["LEG"][1],
            distance_landed=pairs["DISTANCE"][0], distance_attempted=pairs["DISTANCE"][1],
            clinch_landed=pairs["CLINCH"][0], clinch_attempted=pairs["CLINCH"][1],
            ground_landed=pairs["GROUND"][0], ground_attempted=pairs["GROUND"][1],
        ))
    return tuple(out)
