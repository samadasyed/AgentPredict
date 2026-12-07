"""Adapter for fight-canon-db's published JSON files.

fight-canon-db (https://github.com/jadevit/fight-canon-db) is a third party's
compiled MMA database. Besides a large SQLite file it publishes one small JSON
document per event and per fighter, rebuilt daily, at ``db.fightcanon.com/v1/``.
We read these:

* ``events/p/<promotion in hex>.json`` — the promotion's events, newest first;
* ``e/<event id>.json`` — one card: bouts, results and per-round statistics;
* ``f/<fighter id>.json`` — one fighter's measurements and other sources' ids;
* ``sf/<prefix in hex>.json`` — the name search: every fighter with a word
  starting with the prefix in any name they go by. A prefix with too many
  matches is split a letter deeper and its own file is then incomplete;
  ``meta.json`` lists the prefixes that are split.

This module only parses. What is done with the result is decided in
:mod:`agentpredict.ingest.stats_sync`, and the reasons this source is used at
all are in ``docs/DECISIONS.md`` (D-014).

The files are compact: tables are ``{"cols": [...], "rows": [[...], ...]}``.
A bout's statistics are a list with one entry per counting crew; only the
``ufcstats`` entry is taken, so numbers stay comparable with the history
already held. A value the source did not record is ``null``, never ``0``.
"""

from __future__ import annotations

import json
import re
import unicodedata
from dataclasses import dataclass
from datetime import date

from agentpredict import normalize as n
from agentpredict.ingest.records import FighterRecord, RoundStats

__all__ = [
    "SOURCE", "BASE_URL", "STATS_CREW", "ListedEvent", "Bout", "Card", "FighterFile", "SearchHit",
    "event_list_url", "event_url", "fighter_url", "meta_url", "search_url", "parse_event_list",
    "parse_event", "parse_fighter", "parse_search", "parse_search_splits", "name_words",
    "search_prefix", "FormatError",
]

SOURCE = "fightcanon"
BASE_URL = "https://db.fightcanon.com/v1/"
STATS_CREW = "ufcstats"

_OUTCOMES = {("W", "L"): "a", ("L", "W"): "b", ("D", "D"): "draw", ("NC", "NC"): "nc"}

# RoundStats field → the file's column. Control time is the only one that may be null.
_STAT_COLUMNS = {
    "round": "round", "knockdowns": "knockdowns",
    "sig_landed": "sig_str_land", "sig_attempted": "sig_str_att",
    "total_landed": "total_str_land", "total_attempted": "total_str_att",
    "td_landed": "td_land", "td_attempted": "td_att",
    "sub_attempts": "sub_att", "reversals": "reversals", "control_s": "ctrl_sec",
    "head_landed": "head_land", "head_attempted": "head_att",
    "body_landed": "body_land", "body_attempted": "body_att",
    "leg_landed": "leg_land", "leg_attempted": "leg_att",
    "distance_landed": "dist_land", "distance_attempted": "dist_att",
    "clinch_landed": "clinch_land", "clinch_attempted": "clinch_att",
    "ground_landed": "ground_land", "ground_attempted": "ground_att",
}


class FormatError(ValueError):
    """The document is not shaped the way this adapter was written for."""


@dataclass(frozen=True)
class ListedEvent:
    key: str
    name: str
    event_date: date
    bouts: int


@dataclass(frozen=True)
class Bout:
    key: str
    fighter_a_key: str
    fighter_a_name: str
    fighter_b_key: str
    fighter_b_name: str
    outcome: str | None               # 'a' | 'b' | 'draw' | 'nc'; None when not decided
    bout_label: str | None
    time_format: str | None
    method: str | None                # normalised code; None when the source's label is unknown
    method_detail: str | None
    end_round: int | None
    end_time_s: int | None
    referee: str | None
    round_stats: tuple[RoundStats, ...]
    problems: tuple[str, ...] = ()    # what could not be taken at face value


@dataclass(frozen=True)
class Card:
    key: str
    name: str
    event_date: date
    location: str | None
    promotion: str | None
    bouts: tuple[Bout, ...]


@dataclass(frozen=True)
class FighterFile:
    record: FighterRecord
    aliases: dict[str, tuple[str, ...]]   # other sources' ids for this fighter
    last_fight: date | None = None        # their most recent bout anywhere, if the file lists any


@dataclass(frozen=True)
class SearchHit:
    key: str
    name: str
    words: frozenset[str]                 # every word of every name the source knows them by
    fights: int


def event_list_url(promotion: str = "UFC") -> str:
    return f"{BASE_URL}events/p/{promotion.encode().hex()}.json"


def event_url(key: str) -> str:
    return f"{BASE_URL}e/{key}.json"


def fighter_url(key: str) -> str:
    return f"{BASE_URL}f/{key}.json"


def meta_url() -> str:
    return f"{BASE_URL}meta.json"


def search_url(prefix: str) -> str:
    return f"{BASE_URL}sf/{prefix.encode().hex()}.json"


def name_words(name: str | None) -> frozenset[str]:
    """A name as the words the search indexes it under: accents dropped, lower case."""
    decomposed = unicodedata.normalize("NFD", name or "")
    plain = "".join(c for c in decomposed if not 0x300 <= ord(c) <= 0x36F).lower()
    return frozenset(re.findall(r"\w+", plain))


def search_prefix(word: str, splits: frozenset[str]) -> str | None:
    """The prefix whose file lists everyone with ``word`` in a name, or None when
    no single file does (the word is itself a split prefix, or is one letter)."""
    if len(word) < 2:
        return None
    prefix = word[:2]
    while prefix in splits and len(prefix) < len(word):
        prefix = word[:len(prefix) + 1]
    return None if prefix in splits else prefix


def _load(text: str) -> dict:
    try:
        doc = json.loads(text)
    except json.JSONDecodeError as exc:
        raise FormatError(f"not JSON: {exc}") from None
    if not isinstance(doc, dict):
        raise FormatError("top level is not an object")
    return doc


def _table(doc: dict, name: str) -> list[dict]:
    """A ``{"cols", "rows"}`` table as a list of dicts."""
    try:
        cols, rows = doc[name]["cols"], doc[name]["rows"]
    except (KeyError, TypeError):
        raise FormatError(f"missing table {name!r}") from None
    return [dict(zip(cols, row, strict=True)) for row in rows]


def _text(value) -> str | None:
    text = " ".join(str(value).split()) if value is not None else ""
    return text or None


def parse_event_list(text: str) -> list[ListedEvent]:
    out = []
    for row in _table({"events": _load(text)}, "events"):
        try:
            out.append(ListedEvent(str(row["event_id"]), row["name"],
                                   date.fromisoformat(row["date"]), int(row["n"] or 0)))
        except (KeyError, TypeError, ValueError) as exc:
            raise FormatError(f"bad event list row {row!r}: {exc}") from None
    return out


def _round_stats(entries: list[dict], a_key: str, b_key: str,
                 end_round: int | None) -> tuple[RoundStats, ...]:
    """The official crew's rows for one bout; raises ValueError if they cannot be trusted.

    Both fighters must have a row for every round the bout lasted. The source
    is rebuilt while cards are in progress, and a bout caught mid-count has
    its early rounds only: taking those would understate both fighters until
    the next correction, and nothing downstream could tell.
    """
    official = [e for e in entries if e.get("source") == STATS_CREW and not e.get("cage")]
    if not official:
        return ()
    cols, rows = official[0]["cols"], official[0]["rows"]
    out, seen = [], set()
    for raw in rows:
        row = dict(zip(cols, raw, strict=True))
        fighter = str(row["fighter_id"])
        if fighter not in (a_key, b_key):
            raise ValueError(f"statistics for fighter {fighter}, who is not in the bout")
        if (fighter, row["round"]) in seen:
            raise ValueError(f"two rows for fighter {fighter} in round {row['round']}")
        seen.add((fighter, row["round"]))
        values = {field: row.get(column) for field, column in _STAT_COLUMNS.items()}
        missing = sorted(f for f, v in values.items() if v is None and f != "control_s")
        if missing:
            raise ValueError(f"round {row['round']} lacks {', '.join(missing)}")
        out.append(RoundStats(fighter_key=fighter, **{k: None if v is None else int(v)
                                                      for k, v in values.items()}))
    rounds = {key: sorted(r.round for r in out if r.fighter_key == key) for key in (a_key, b_key)}
    if rounds[a_key] != rounds[b_key]:
        raise ValueError("the two fighters have statistics for different rounds")
    if end_round is not None and rounds[a_key] != list(range(1, end_round + 1)):
        raise ValueError(f"rounds {rounds[a_key]} of a bout that ended in round {end_round}")
    return tuple(out)


def parse_event(text: str) -> Card:
    doc = _load(text)
    try:
        event = doc["event"]
        key, name = str(event["event_id"]), event["name"]
        event_date = date.fromisoformat(event["date"])
    except (KeyError, TypeError, ValueError) as exc:
        raise FormatError(f"bad event header: {exc}") from None
    stats = doc.get("stats") or {}

    bouts = []
    for row in _table(doc, "fights"):
        try:
            fight_key = str(row["fight_id"])
            a_key, b_key = str(row["a_id"]), str(row["b_id"])
            a_name, b_name = row["a_name"], row["b_name"]
            results = (row["a_res"], row["b_res"])
        except KeyError as exc:
            raise FormatError(f"fight row lacks {exc}") from None
        problems = []

        outcome = _OUTCOMES.get(results)
        if outcome is None and any(results):
            problems.append(f"unreadable result {results!r}")
        try:
            method = n.normalize_method(row.get("method"))
        except ValueError:
            method = None
            problems.append(f"unknown method {row.get('method')!r}")
        try:
            end_time_s = n.parse_clock(row.get("end_time"))
        except ValueError:
            end_time_s = None
            problems.append(f"unreadable end time {row.get('end_time')!r}")
        end_round = row.get("end_round")
        end_round = int(end_round) if end_round is not None else None
        try:
            round_stats = _round_stats(stats.get(fight_key, []), a_key, b_key, end_round)
        except (ValueError, KeyError, TypeError) as exc:
            round_stats = ()
            problems.append(f"statistics not used: {exc}")
        bouts.append(Bout(
            key=fight_key, fighter_a_key=a_key, fighter_a_name=a_name,
            fighter_b_key=b_key, fighter_b_name=b_name, outcome=outcome,
            bout_label=_text(row.get("weight_class")), time_format=_text(row.get("time_format")),
            method=method, method_detail=_text(row.get("details")),
            end_round=end_round,
            end_time_s=end_time_s, referee=_text(row.get("referee")),
            round_stats=round_stats, problems=tuple(problems),
        ))
    return Card(key, name, event_date, _text(event.get("location")), event.get("promotion"),
                tuple(bouts))


def parse_fighter(text: str) -> FighterFile:
    doc = _load(text)
    try:
        f = doc["fighter"]
        key, name = str(f["fighter_id"]), f["name"]
    except (KeyError, TypeError) as exc:
        raise FormatError(f"bad fighter header: {exc}") from None

    def number(value) -> float | None:
        return float(value) if value is not None else None

    try:
        stance = n.parse_stance(f.get("stance"))
    except ValueError:
        stance = None
    dob = f.get("dob")
    record = FighterRecord(
        source=SOURCE, key=key, name=name, nickname=_text(f.get("nickname")),
        date_of_birth=date.fromisoformat(dob) if dob else None,
        height_in=number(f.get("height_in")), reach_in=number(f.get("reach_in")),
        weight_lb=number(f.get("weight_lbs")), stance=stance,
    )
    aliases = {source: tuple(str(i) for i in ids) for source, ids in (doc.get("aliases") or {}).items()}
    fought = []                           # the history is a cross-check, not something we load
    try:
        history = _table(doc, "fights")
    except (FormatError, ValueError):
        history = []
    for row in history:
        try:
            fought.append(date.fromisoformat(row["date"]))
        except (KeyError, TypeError, ValueError):
            continue
    return FighterFile(record, aliases, max(fought, default=None))


def parse_search_splits(text: str) -> frozenset[str]:
    """From ``meta.json``: the fighter-name prefixes whose search file is incomplete."""
    try:
        return frozenset(str(prefix) for prefix in _load(text)["splits"]["sf"])
    except (KeyError, TypeError):
        raise FormatError("meta.json does not list the split search prefixes") from None


def parse_search(text: str) -> list[SearchHit]:
    doc = _load(text)
    if doc.get("split") is not False:
        raise FormatError("a split search file lists only some of its matches")
    out = []
    for row in _table({"hits": doc}, "hits"):
        try:
            out.append(SearchHit(str(row["fighter_id"]), row["name"],
                                 frozenset(row["words"].split()), int(row["n"] or 0)))
        except (KeyError, TypeError, ValueError, AttributeError) as exc:
            raise FormatError(f"bad search row {row!r}: {exc}") from None
    return out
