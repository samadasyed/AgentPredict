"""Turn stored notes into what the pages show.

A note's text is shown as plain text, escaped like any other string: nothing a
language model wrote is ever marked safe. Beside it go a label saying who
wrote it and that it does not set the forecast, and the evidence list, which
is produced by code from the same facts the note was written from
(:func:`agentpredict.analysis.facts.evidence`) and so holds whether or not
the prose is any good.
"""

from __future__ import annotations

import re
import sqlite3
from dataclasses import dataclass

from agentpredict.analysis import facts, notes
from agentpredict.analysis.notes import MODEL, MOVE, PREVIEW, Note

__all__ = ["NoteView", "LatestLine", "for_bout", "latest", "opening"]

_HEADINGS = {MOVE: "Price move", PREVIEW: "Preview"}
_WRITERS = {MODEL: "Written by AI", "template": "Written automatically"}
# A full stop that ends a sentence: not the one in "vs." or "Jr.", nor a decimal point.
_SENTENCE = re.compile(r"(?<!\bvs)(?<!\bJr)(?<!\bSr)(?<!\bSt)[.!?](?=\s+[A-Z]|\s*$)")


@dataclass(frozen=True)
class NoteView:
    note: Note
    heading: str
    paragraphs: list[str]
    written_by: str             # "Written by AI" | "Written automatically"
    evidence: list[str]


@dataclass(frozen=True)
class LatestLine:
    """One row of the home page's list."""

    url: str
    bout: str
    kind: str
    created_at: str
    sentence: str


def opening(text: str, sentences: int = 2) -> str:
    """The first sentences of a note: enough to say more than the card table already does."""
    ends = [found.end() for found in _SENTENCE.finditer(text)][:sentences]
    return text[:ends[-1]].strip() if ends else text.strip()


def _view(note: Note) -> NoteView:
    paragraphs = [part.strip() for part in note.text.split("\n") if part.strip()]
    return NoteView(note, _HEADINGS[note.kind], paragraphs, _WRITERS[note.source],
                    facts.evidence(note.basis))


def _same_fighters(note: Note, a_id: int, b_id: int) -> bool:
    return (note.basis["a"]["fighter_id"], note.basis["b"]["fighter_id"]) == (a_id, b_id)


def for_bout(conn: sqlite3.Connection, fight_id: int, a_id: int, b_id: int) -> list[NoteView]:
    """The bout's latest price-move note, if any, then its preview.

    A note written before an opponent changed is about a different bout and is
    left out until the next pass rewrites it.
    """
    found = [notes.latest(conn, fight_id, kind) for kind in (MOVE, PREVIEW)]
    return [_view(note) for note in found if note and _same_fighters(note, a_id, b_id)]


def latest(conn: sqlite3.Connection, *, limit: int = 5) -> list[LatestLine]:
    lines = []
    for note in notes.recent(conn, limit=limit):
        bout = conn.execute(
            """SELECT e.slug AS event, a.slug AS a, b.slug AS b, f.fighter_a_id, f.fighter_b_id
               FROM fights f JOIN events e USING (event_id)
               JOIN fighters a ON a.fighter_id = f.fighter_a_id
               JOIN fighters b ON b.fighter_id = f.fighter_b_id
               WHERE f.fight_id = ?""", (note.fight_id,)).fetchone()
        if not _same_fighters(note, bout["fighter_a_id"], bout["fighter_b_id"]):
            continue
        lines.append(LatestLine(f"/events/{bout['event']}/{bout['a']}-vs-{bout['b']}",
                                facts.bout_name(note.basis), _HEADINGS[note.kind],
                                note.created_at, opening(note.text)))
    return lines
