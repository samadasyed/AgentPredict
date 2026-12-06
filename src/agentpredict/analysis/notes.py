"""The stored notes: append one, read the latest.

A note is never edited. When the numbers under a preview move, or a price
moves again, a new row is written and the site shows the newest of each kind
for the bout; the older rows stay as the record of what was published.
"""

from __future__ import annotations

import json
import sqlite3
from dataclasses import dataclass
from datetime import UTC, datetime

from agentpredict.ledger import canonical_json

__all__ = ["Note", "PREVIEW", "MOVE", "MODEL", "TEMPLATE", "store", "latest", "recent"]

PREVIEW, MOVE = "preview", "move"
MODEL, TEMPLATE = "model", "template"


@dataclass(frozen=True)
class Note:
    analysis_id: int
    fight_id: int
    kind: str                    # 'preview' | 'move'
    created_at: str
    basis: dict                  # the facts the text was written from
    text: str
    source: str                  # 'model' | 'template'
    model_tag: str | None
    prompt_version: str
    seed: int | None
    check: dict                  # see agentpredict.analysis.job.Draft.check


def _note(row: sqlite3.Row) -> Note:
    return Note(row["analysis_id"], row["fight_id"], row["kind"], row["created_at"],
                json.loads(row["basis_json"]), row["text"], row["source"], row["model_tag"],
                row["prompt_version"], row["seed"], json.loads(row["check_json"]))


def store(conn: sqlite3.Connection, *, fight_id: int, kind: str, basis: dict, text: str,
          source: str, prompt_version: str, check: dict, model_tag: str | None = None,
          seed: int | None = None, now: datetime | None = None) -> Note:
    created = (now or datetime.now(UTC)).astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
    cursor = conn.execute(
        """INSERT INTO analyses (fight_id, kind, created_at, basis_json, text, source, model_tag,
                                 prompt_version, seed, check_json)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
        (fight_id, kind, created, canonical_json(basis), text, source, model_tag, prompt_version,
         seed, canonical_json(check)))
    return Note(cursor.lastrowid, fight_id, kind, created, basis, text, source, model_tag,
                prompt_version, seed, check)


def latest(conn: sqlite3.Connection, fight_id: int, kind: str) -> Note | None:
    row = conn.execute(
        "SELECT * FROM analyses WHERE fight_id = ? AND kind = ? ORDER BY analysis_id DESC LIMIT 1",
        (fight_id, kind)).fetchone()
    return _note(row) if row else None


def recent(conn: sqlite3.Connection, *, limit: int = 5) -> list[Note]:
    """The notes worth showing first, across all bouts still to be fought: only the latest
    of each kind per bout. The newest day leads; within a day a price move is news and goes
    first (newest first), then the previews in card order, so the main event leads them."""
    rows = conn.execute(
        """SELECT n.* FROM analyses n JOIN fights f USING (fight_id)
           WHERE f.status = 'scheduled'
             AND n.analysis_id = (SELECT MAX(analysis_id) FROM analyses
                                  WHERE fight_id = n.fight_id AND kind = n.kind)
           ORDER BY substr(n.created_at, 1, 10) DESC, n.kind = 'move' DESC,
                    CASE WHEN n.kind = 'move' THEN n.created_at END DESC,
                    f.card_position IS NULL, f.card_position, n.fight_id LIMIT ?""",
        (limit,)).fetchall()
    return [_note(row) for row in rows]
