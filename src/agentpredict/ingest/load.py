"""Idempotent writes of ingestion records into the normalized tables.

Loading the same record twice leaves the database unchanged; loading a
corrected record updates the row in place. Identity is the record's
``(source, key)`` pair resolved through the ``*_xref`` tables.

Several sources describe the same real-world entities, so an unknown
``(source, key)`` is first matched against what we already hold — a fighter by
normalised name, an event by date, a bout by event and fighter pair — and
linked rather than duplicated. The source that first created an entity owns
it: its later records update the row, while other sources only fill in facts
that were missing. A disagreement between sources is written to
``data_discrepancies`` for review, never resolved silently.
"""

from __future__ import annotations

import sqlite3
from dataclasses import astuple, fields

from agentpredict import normalize
from agentpredict.ingest.identity import find_fighter, name_key
from agentpredict.ingest.records import EventRecord, FighterRecord, FightRecord, RoundStats

__all__ = ["LoadError", "upsert_fighter", "upsert_event", "upsert_fight", "link_fighter",
           "link_event", "resolve", "owner"]

_STATUS_RANK = {"scheduled": 0, "cancelled": 1, "completed": 2}

_NOW = "strftime('%Y-%m-%dT%H:%M:%SZ', 'now')"


class LoadError(Exception):
    pass


def resolve(conn: sqlite3.Connection, entity: str, source: str, key: str) -> int | None:
    """Canonical id for a source identifier, or None. ``entity``: fighter | event | fight."""
    row = conn.execute(
        f"SELECT {entity}_id FROM {entity}_xref WHERE source = ? AND source_key = ?", (source, key)
    ).fetchone()
    return row[0] if row else None


def _unique_slug(conn: sqlite3.Connection, table: str, base: str) -> str:
    slug, n = base, 1
    while conn.execute(f"SELECT 1 FROM {table} WHERE slug = ?", (slug,)).fetchone():
        n += 1
        slug = f"{base}-{n}"
    return slug


def _iso(value) -> str | None:
    return value.isoformat() if value is not None else None


def owner(conn: sqlite3.Connection, entity: str, entity_id: int) -> str | None:
    """The source that first described an entity (the earliest xref row)."""
    row = conn.execute(
        f"SELECT source FROM {entity}_xref WHERE {entity}_id = ? ORDER BY rowid LIMIT 1",
        (entity_id,),
    ).fetchone()
    return row[0] if row else None


def _has_xref_from(conn: sqlite3.Connection, entity: str, entity_id: int, source: str) -> bool:
    return conn.execute(
        f"SELECT 1 FROM {entity}_xref WHERE {entity}_id = ? AND source = ?", (entity_id, source)
    ).fetchone() is not None


def _note_discrepancy(conn, entity: str, entity_id: int, field: str, held, source: str, other) -> None:
    conn.execute(
        """INSERT INTO data_discrepancies (entity, entity_id, field, held_value, other_source, other_value)
           VALUES (?, ?, ?, ?, ?, ?)
           ON CONFLICT (entity, entity_id, field, other_source) DO UPDATE SET
               held_value = excluded.held_value, other_value = excluded.other_value
           WHERE held_value IS NOT excluded.held_value OR other_value IS NOT excluded.other_value""",
        (entity, entity_id, field, None if held is None else str(held), source,
         None if other is None else str(other)),
    )


def _fill_missing(conn, table: str, id_column: str, entity: str, entity_id: int, source: str,
                  facts: dict, *, compare: tuple[str, ...] = ()) -> None:
    """Non-owner merge: set columns that are NULL; report conflicts on ``compare`` columns."""
    row = conn.execute(
        f"SELECT {', '.join(facts)} FROM {table} WHERE {id_column} = ?", (entity_id,)
    ).fetchone()
    updates = {}
    for column, value in facts.items():
        held = row[column]
        if value is None:
            continue
        if held is None:
            updates[column] = value
        elif column in compare and held != value:
            _note_discrepancy(conn, entity, entity_id, column, held, source, value)
    if updates:
        assignments = ", ".join(f"{c} = ?" for c in updates)
        conn.execute(
            f"UPDATE {table} SET {assignments}, updated_at = {_NOW} WHERE {id_column} = ?",
            (*updates.values(), entity_id),
        )


def upsert_fighter(
    conn: sqlite3.Connection, rec: FighterRecord, *, match_existing: bool = True
) -> int:
    """Insert or update a fighter; returns our fighter id.

    ``match_existing=False`` is for callers that have already tried to match
    the name with better context (weight class, date) and found nobody.
    """
    values = (rec.name, rec.nickname, _iso(rec.date_of_birth), rec.height_in, rec.reach_in,
              rec.weight_lb, rec.stance)
    fighter_id = resolve(conn, "fighter", rec.source, rec.key)
    if fighter_id is None and match_existing:
        # An existing fighter this unknown key plausibly refers to: one this
        # source has not already described under another key, matched by name
        # (see identity.find_fighter). A name shared by several is not guessed.
        match = find_fighter(conn, rec.name, exclude_source=rec.source)
        if match.fighter_id is not None and not match.ambiguous:
            fighter_id = match.fighter_id
            link_fighter(conn, rec.source, rec.key, fighter_id, matched_by=match.method)

    if fighter_id is not None and owner(conn, "fighter", fighter_id) != rec.source:
        _fill_missing(
            conn, "fighters", "fighter_id", "fighter", fighter_id, rec.source,
            {"nickname": rec.nickname, "date_of_birth": _iso(rec.date_of_birth),
             "height_in": rec.height_in, "reach_in": rec.reach_in, "weight_lb": rec.weight_lb,
             "stance": rec.stance},
            compare=("date_of_birth", "height_in", "reach_in", "stance"),
        )
        return fighter_id

    if fighter_id is not None:
        # COALESCE keeps a known attribute when a later, sparser record omits it.
        params = {
            "id": fighter_id, "name": rec.name, "name_key": name_key(rec.name),
            "nickname": rec.nickname, "dob": _iso(rec.date_of_birth), "height": rec.height_in,
            "reach": rec.reach_in, "weight": rec.weight_lb, "stance": rec.stance,
            "doc": rec.doc_id,
        }
        conn.execute(
            f"""UPDATE fighters SET
                    name = :name, name_key = :name_key,
                    nickname = COALESCE(:nickname, nickname),
                    date_of_birth = COALESCE(:dob, date_of_birth),
                    height_in = COALESCE(:height, height_in),
                    reach_in = COALESCE(:reach, reach_in),
                    weight_lb = COALESCE(:weight, weight_lb),
                    stance = COALESCE(:stance, stance),
                    source_doc_id = COALESCE(:doc, source_doc_id), updated_at = {_NOW}
                WHERE fighter_id = :id
                  AND (name, name_key, nickname, date_of_birth, height_in, reach_in, weight_lb, stance)
                      IS NOT (:name, :name_key, COALESCE(:nickname, nickname), COALESCE(:dob, date_of_birth),
                              COALESCE(:height, height_in), COALESCE(:reach, reach_in),
                              COALESCE(:weight, weight_lb), COALESCE(:stance, stance))""",
            params,
        )
        return fighter_id
    slug = _unique_slug(conn, "fighters", normalize.slugify(rec.name))
    cur = conn.execute(
        """INSERT INTO fighters (slug, name, nickname, date_of_birth, height_in, reach_in,
                                 weight_lb, stance, source_doc_id, name_key)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
        (slug, *values, rec.doc_id, name_key(rec.name)),
    )
    link_fighter(conn, rec.source, rec.key, cur.lastrowid, matched_by="created")
    return cur.lastrowid


def link_fighter(
    conn: sqlite3.Connection, source: str, key: str, fighter_id: int, *, matched_by: str = "exact"
) -> None:
    """Record that ``(source, key)`` identifies an existing fighter."""
    conn.execute(
        "INSERT INTO fighter_xref (source, source_key, fighter_id, matched_by) VALUES (?, ?, ?, ?)",
        (source, key, fighter_id, matched_by),
    )


def link_event(conn: sqlite3.Connection, source: str, key: str, event_id: int) -> None:
    """Record that ``(source, key)`` identifies an existing event.

    For a source that only adds to events we already hold: unlike
    :func:`upsert_event` this never creates an event or changes its status.
    """
    conn.execute(
        "INSERT INTO event_xref (source, source_key, event_id) VALUES (?, ?, ?)",
        (source, key, event_id),
    )


def upsert_event(conn: sqlite3.Connection, rec: EventRecord) -> int:
    values = (rec.name, rec.event_date.isoformat(), rec.location, rec.status)
    event_id = resolve(conn, "event", rec.source, rec.key)
    if event_id is None:
        event_id = _match_event(conn, rec)
        if event_id is not None:
            conn.execute(
                "INSERT INTO event_xref (source, source_key, event_id) VALUES (?, ?, ?)",
                (rec.source, rec.key, event_id),
            )

    if event_id is not None and owner(conn, "event", event_id) != rec.source:
        _fill_missing(conn, "events", "event_id", "event", event_id, rec.source,
                      {"location": rec.location})
        _advance_status(conn, "events", "event_id", event_id, rec.status)
        return event_id

    if event_id is not None:
        conn.execute(
            f"""UPDATE events SET name = ?, event_date = ?, location = COALESCE(?, location),
                                  status = ?, source_doc_id = COALESCE(?, source_doc_id),
                                  updated_at = {_NOW}
                WHERE event_id = ?
                  AND (name, event_date, location, status)
                      IS NOT (?, ?, COALESCE(?, location), ?)""",
            (*values, rec.doc_id, event_id, *values),
        )
        return event_id
    slug = _unique_slug(conn, "events", normalize.slugify(rec.name))
    cur = conn.execute(
        """INSERT INTO events (slug, name, event_date, location, status, source_doc_id)
           VALUES (?, ?, ?, ?, ?, ?)""",
        (slug, *values, rec.doc_id),
    )
    conn.execute(
        "INSERT INTO event_xref (source, source_key, event_id) VALUES (?, ?, ?)",
        (rec.source, rec.key, cur.lastrowid),
    )
    return cur.lastrowid


def _match_event(conn: sqlite3.Connection, rec: EventRecord) -> int | None:
    """An existing event on the same date that this source has not yet described.

    The UFC has, rarely, run two cards on one day; then the closer name wins.
    """
    candidates = [
        (event_id, name)
        for event_id, name in conn.execute(
            "SELECT event_id, name FROM events WHERE event_date = ?", (rec.event_date.isoformat(),)
        )
        if not _has_xref_from(conn, "event", event_id, rec.source)
    ]
    if not candidates:
        return None
    if len(candidates) == 1:
        return candidates[0][0]
    wanted = set(name_key(rec.name).split())

    def overlap(candidate) -> float:
        tokens = set(name_key(candidate[1]).split())
        return len(wanted & tokens) / max(1, len(wanted | tokens))

    best = max(candidates, key=overlap)
    return best[0] if overlap(best) >= 0.5 else None


def _advance_status(conn, table: str, id_column: str, entity_id: int, status: str) -> None:
    """Move scheduled → cancelled → completed, never backwards."""
    held = conn.execute(f"SELECT status FROM {table} WHERE {id_column} = ?", (entity_id,)).fetchone()[0]
    if _STATUS_RANK[status] > _STATUS_RANK[held]:
        conn.execute(
            f"UPDATE {table} SET status = ?, updated_at = {_NOW} WHERE {id_column} = ?",
            (status, entity_id),
        )


_FIGHT_COLUMNS = (
    "event_id", "card_position", "fighter_a_id", "fighter_b_id", "weight_class", "gender",
    "is_title_fight", "is_interim_title", "bout_label", "scheduled_rounds", "time_format",
    "status", "outcome", "method", "method_detail", "end_round", "end_time_s", "duration_s",
    "referee",
)
_STAT_COLUMNS = tuple(f.name for f in fields(RoundStats) if f.name != "fighter_key")


_FLIP = {"a": "b", "b": "a"}


def upsert_fight(conn: sqlite3.Connection, rec: FightRecord) -> int:
    event_id = resolve(conn, "event", rec.source, rec.event_key)
    a_id = resolve(conn, "fighter", rec.source, rec.fighter_a_key)
    b_id = resolve(conn, "fighter", rec.source, rec.fighter_b_key)
    if event_id is None or a_id is None or b_id is None:
        raise LoadError(
            f"fight {rec.source}:{rec.key} refers to an unloaded entity "
            f"(event={event_id}, a={a_id}, b={b_id}) — load events and fighters first"
        )

    label = normalize.parse_bout_label(rec.bout_label) if rec.bout_label else None
    fmt = normalize.parse_time_format(rec.time_format)
    duration = None
    if rec.end_round is not None and rec.end_time_s is not None:
        # A source that reports the round but not the format (Wikipedia) can
        # only be describing five-minute rounds: every other format in UFC
        # history is a pre-2001 bout that our stats sources describe explicitly.
        assumed = fmt or normalize.TimeFormat(None, (300,) * rec.end_round)
        duration = normalize.fight_duration_s(rec.end_round, rec.end_time_s, assumed)

    fight_id = resolve(conn, "fight", rec.source, rec.key)
    if fight_id is None:
        fight_id = _match_fight(conn, rec.source, event_id, a_id, b_id)
        if fight_id is not None:
            conn.execute(
                "INSERT INTO fight_xref (source, source_key, fight_id) VALUES (?, ?, ?)",
                (rec.source, rec.key, fight_id),
            )

    # The stored A/B order is permanent (ledger forecasts are expressed in it),
    # so a record listing the fighters the other way round is mirrored to fit.
    outcome = rec.outcome
    if fight_id is not None:
        stored_a = conn.execute(
            "SELECT fighter_a_id FROM fights WHERE fight_id = ?", (fight_id,)
        ).fetchone()[0]
        if stored_a == b_id:
            a_id, b_id = b_id, a_id
            outcome = _FLIP.get(outcome, outcome)

    values = (
        event_id, rec.card_position, a_id, b_id,
        label.weight_class if label else None,
        label.gender if label else None,
        int(label.is_title_fight) if label else 0,
        int(label.is_interim_title) if label else 0,
        rec.bout_label, fmt.scheduled_rounds if fmt else None, rec.time_format,
        rec.status, outcome, rec.method, rec.method_detail, rec.end_round, rec.end_time_s,
        duration, rec.referee,
    )

    if fight_id is None:
        cur = conn.execute(
            f"INSERT INTO fights ({', '.join(_FIGHT_COLUMNS)}, source_doc_id) "
            f"VALUES ({', '.join('?' * len(_FIGHT_COLUMNS))}, ?)",
            (*values, rec.doc_id),
        )
        fight_id = cur.lastrowid
        conn.execute(
            "INSERT INTO fight_xref (source, source_key, fight_id) VALUES (?, ?, ?)",
            (rec.source, rec.key, fight_id),
        )
    elif owner(conn, "fight", fight_id) == rec.source:
        assignments = ", ".join(f"{c} = ?" for c in _FIGHT_COLUMNS)
        conn.execute(
            f"""UPDATE fights SET {assignments},
                       source_doc_id = COALESCE(?, source_doc_id), updated_at = {_NOW}
                WHERE fight_id = ? AND ({', '.join(_FIGHT_COLUMNS)}) IS NOT
                      ({', '.join('?' * len(_FIGHT_COLUMNS))})""",
            (*values, rec.doc_id, fight_id, *values),
        )
    else:
        _merge_fight_from_other_source(conn, fight_id, rec.source, dict(zip(_FIGHT_COLUMNS, values, strict=True)))

    if rec.round_stats:
        ids = {rec.fighter_a_key: resolve(conn, "fighter", rec.source, rec.fighter_a_key),
               rec.fighter_b_key: resolve(conn, "fighter", rec.source, rec.fighter_b_key)}
        _replace_round_stats(conn, rec, fight_id, ids)
    return fight_id


def _match_fight(conn, source: str, event_id: int, a_id: int, b_id: int) -> int | None:
    """An existing live bout between these two fighters on this card, in either order."""
    rows = conn.execute(
        """SELECT fight_id FROM fights
           WHERE event_id = ? AND status <> 'cancelled'
             AND ((fighter_a_id = ? AND fighter_b_id = ?) OR (fighter_a_id = ? AND fighter_b_id = ?))
           ORDER BY fight_id""",
        (event_id, a_id, b_id, b_id, a_id),
    ).fetchall()
    candidates = [r[0] for r in rows if not _has_xref_from(conn, "fight", r[0], source)]
    return candidates[0] if len(candidates) == 1 else None


def _merge_fight_from_other_source(conn, fight_id: int, source: str, facts: dict) -> None:
    """A non-owning source may complete a bout and fill gaps, but not rewrite it."""
    held = conn.execute(
        "SELECT status, outcome FROM fights WHERE fight_id = ?", (fight_id,)
    ).fetchone()
    if held["status"] == "scheduled" and facts["status"] == "completed":
        # The result arrived from another source first: record it in full.
        result_columns = ("status", "outcome", "method", "method_detail", "end_round",
                          "end_time_s", "duration_s")
        assignments = ", ".join(f"{c} = ?" for c in result_columns)
        conn.execute(
            f"UPDATE fights SET {assignments}, updated_at = {_NOW} WHERE fight_id = ?",
            (*(facts[c] for c in result_columns), fight_id),
        )
    descriptive = {k: facts[k] for k in (
        "card_position", "weight_class", "gender", "bout_label", "scheduled_rounds",
        "time_format", "outcome", "method", "method_detail", "end_round", "end_time_s",
        "duration_s", "referee")}
    _fill_missing(conn, "fights", "fight_id", "fight", fight_id, source, descriptive,
                  compare=("outcome", "method", "end_round", "end_time_s"))


def _replace_round_stats(conn, rec: FightRecord, fight_id: int, ids: dict[str, int]) -> None:
    rows = []
    for stats in rec.round_stats:
        if stats.fighter_key not in ids:
            raise LoadError(
                f"fight {rec.source}:{rec.key}: round stats for {stats.fighter_key!r}, "
                "who is not one of the two fighters"
            )
        rows.append((fight_id, ids[stats.fighter_key], *astuple(stats)[1:]))
    existing = conn.execute(
        f"SELECT fight_id, fighter_id, {', '.join(_STAT_COLUMNS)} FROM fight_round_stats "
        "WHERE fight_id = ? ORDER BY fighter_id, round",
        (fight_id,),
    ).fetchall()
    if sorted(rows, key=lambda r: (r[1], r[2])) == [tuple(r) for r in existing]:
        return
    conn.execute("DELETE FROM fight_round_stats WHERE fight_id = ?", (fight_id,))
    conn.executemany(
        f"INSERT INTO fight_round_stats (fight_id, fighter_id, {', '.join(_STAT_COLUMNS)}) "
        f"VALUES (?, ?, {', '.join('?' * len(_STAT_COLUMNS))})",
        rows,
    )
    # Statistics are replaced as a whole, so the bout has one supplier at a time.
    conn.execute(
        f"""INSERT INTO fight_stat_sources (fight_id, source, source_doc_id) VALUES (?, ?, ?)
            ON CONFLICT (fight_id) DO UPDATE SET source = excluded.source,
                source_doc_id = excluded.source_doc_id, updated_at = {_NOW}""",
        (fight_id, rec.source, rec.doc_id),
    )
