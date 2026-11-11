"""Idempotent writes of ingestion records into the normalized tables.

Loading the same record twice leaves the database unchanged; loading a
corrected record updates the row in place. Identity is the record's
``(source, key)`` pair resolved through the ``*_xref`` tables, so the same
real-world entity arriving from a second source can be attached to an existing
row with :func:`link_fighter` instead of being duplicated.
"""

from __future__ import annotations

import sqlite3
from dataclasses import astuple, fields

from agentpredict import normalize
from agentpredict.ingest.records import EventRecord, FighterRecord, FightRecord, RoundStats

__all__ = ["LoadError", "upsert_fighter", "upsert_event", "upsert_fight", "link_fighter", "resolve"]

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


def upsert_fighter(conn: sqlite3.Connection, rec: FighterRecord) -> int:
    values = (rec.name, rec.nickname, _iso(rec.date_of_birth), rec.height_in, rec.reach_in,
              rec.weight_lb, rec.stance)
    fighter_id = resolve(conn, "fighter", rec.source, rec.key)
    if fighter_id is not None:
        # COALESCE keeps a known attribute when a later, sparser record omits it.
        conn.execute(
            f"""UPDATE fighters SET
                    name = ?, nickname = COALESCE(?, nickname),
                    date_of_birth = COALESCE(?, date_of_birth),
                    height_in = COALESCE(?, height_in), reach_in = COALESCE(?, reach_in),
                    weight_lb = COALESCE(?, weight_lb), stance = COALESCE(?, stance),
                    source_doc_id = COALESCE(?, source_doc_id), updated_at = {_NOW}
                WHERE fighter_id = ?
                  AND (name, nickname, date_of_birth, height_in, reach_in, weight_lb, stance)
                      IS NOT (?, COALESCE(?, nickname), COALESCE(?, date_of_birth),
                              COALESCE(?, height_in), COALESCE(?, reach_in),
                              COALESCE(?, weight_lb), COALESCE(?, stance))""",
            (*values, rec.doc_id, fighter_id, *values),
        )
        return fighter_id
    slug = _unique_slug(conn, "fighters", normalize.slugify(rec.name))
    cur = conn.execute(
        """INSERT INTO fighters (slug, name, nickname, date_of_birth, height_in, reach_in,
                                 weight_lb, stance, source_doc_id)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
        (slug, *values, rec.doc_id),
    )
    link_fighter(conn, rec.source, rec.key, cur.lastrowid)
    return cur.lastrowid


def link_fighter(conn: sqlite3.Connection, source: str, key: str, fighter_id: int) -> None:
    """Record that ``(source, key)`` identifies an existing fighter."""
    conn.execute(
        "INSERT INTO fighter_xref (source, source_key, fighter_id) VALUES (?, ?, ?)",
        (source, key, fighter_id),
    )


def upsert_event(conn: sqlite3.Connection, rec: EventRecord) -> int:
    values = (rec.name, rec.event_date.isoformat(), rec.location, rec.status)
    event_id = resolve(conn, "event", rec.source, rec.key)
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


_FIGHT_COLUMNS = (
    "event_id", "card_position", "fighter_a_id", "fighter_b_id", "weight_class", "gender",
    "is_title_fight", "is_interim_title", "bout_label", "scheduled_rounds", "time_format",
    "status", "outcome", "method", "method_detail", "end_round", "end_time_s", "duration_s",
    "referee",
)
_STAT_COLUMNS = tuple(f.name for f in fields(RoundStats) if f.name != "fighter_key")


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
        duration = normalize.fight_duration_s(rec.end_round, rec.end_time_s, fmt)

    values = (
        event_id, rec.card_position, a_id, b_id,
        label.weight_class if label else None,
        label.gender if label else None,
        int(label.is_title_fight) if label else 0,
        int(label.is_interim_title) if label else 0,
        rec.bout_label, fmt.scheduled_rounds if fmt else None, rec.time_format,
        rec.status, rec.outcome, rec.method, rec.method_detail, rec.end_round, rec.end_time_s,
        duration, rec.referee,
    )

    fight_id = resolve(conn, "fight", rec.source, rec.key)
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
    else:
        assignments = ", ".join(f"{c} = ?" for c in _FIGHT_COLUMNS)
        conn.execute(
            f"""UPDATE fights SET {assignments},
                       source_doc_id = COALESCE(?, source_doc_id), updated_at = {_NOW}
                WHERE fight_id = ? AND ({', '.join(_FIGHT_COLUMNS)}) IS NOT
                      ({', '.join('?' * len(_FIGHT_COLUMNS))})""",
            (*values, rec.doc_id, fight_id, *values),
        )

    if rec.round_stats:
        _replace_round_stats(conn, rec, fight_id, {rec.fighter_a_key: a_id, rec.fighter_b_key: b_id})
    return fight_id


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
