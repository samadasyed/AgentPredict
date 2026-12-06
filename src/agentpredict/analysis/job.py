"""One pass: decide which notes are due, write them, check them, store them.

What is due, in the order it is written:

1. a *move* note for a bout on the next card whose market price has moved 4
   points or more in 24 hours while the price is firm, at most one per bout
   per 12 hours;
2. a *preview* for a bout on the next card that has a model forecast and no
   preview yet, or whose preview was built on numbers that have since moved
   (:func:`agentpredict.analysis.basis.stale_reason`), main event first;
3. a second try at a preview that fell back to the template only because the
   language model could not be reached, once that template is six hours old.

A pass writes at most ``limit`` notes, because each one is about half a
minute of a machine other people use; the rest wait for the next hour.

Each note gets up to three attempts with different seeds. The first text to
pass the check is stored; if none does, the template is stored with the
reasons. If the language model cannot be reached at all the template is
stored at once and the model is left alone for the rest of the pass, so a
dead or busy service costs one timeout and never a failed pass.
"""

from __future__ import annotations

import sqlite3
import time
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from typing import Protocol

from . import basis as facts_basis
from . import facts, notes
from .check import check
from .notes import MODEL, MOVE, PREVIEW, TEMPLATE
from .ollama import Unavailable
from .prompts import PROMPT_VERSION, messages

__all__ = ["Writer", "Draft", "Task", "AnalyzeReport", "compose", "due", "run", "DEFAULT_LIMIT",
           "ATTEMPTS", "MOVE_EVERY", "RETRY_TEMPLATE_AFTER"]

DEFAULT_LIMIT = 3                            # notes per pass
ATTEMPTS = 3                                 # the first try and two retries
MOVE_EVERY = timedelta(hours=12)
RETRY_TEMPLATE_AFTER = timedelta(hours=6)
# Stop starting notes once a pass has spent this long writing: the refresh pass
# still has report cards and a backup to do inside its own time limit.
_PASS_BUDGET_S = 300.0


class Writer(Protocol):
    model: str

    def write(self, system: str, prompt: str, *, seed: int) -> str: ...


@dataclass(frozen=True)
class Draft:
    """A text ready to store, and how it was arrived at."""

    text: str
    source: str                  # 'model' | 'template'
    seed: int | None
    model_tag: str | None
    check: dict                  # the stored text's check, each attempt's, and why a template
    calls: int                   # requests made to the language model
    unavailable: bool            # a template only because the model could not be reached


@dataclass(frozen=True)
class Task:
    fight_id: int
    kind: str
    why: str
    basis: dict
    retry: bool = False          # a second try for an existing template preview


@dataclass
class AnalyzeReport:
    written: list[dict] = field(default_factory=list)
    model_calls: int = 0
    up_to_date: int = 0          # bouts on the next card with nothing due
    left_for_later: int = 0      # notes due but over this pass's limit
    notes: list[str] = field(default_factory=list)

    def as_dict(self) -> dict:
        return dict(self.__dict__)


def compose(basis: dict, writer: Writer | None, *, seed: int, attempts: int = ATTEMPTS) -> Draft:
    """Write a note from ``basis``: the language model if it passes the check, else the template.

    ``writer`` None means the model is known to be out of reach.
    """
    system, prompt = messages(basis)
    tried, reason, unavailable = [], "the language model was not tried", writer is None
    for attempt in range(attempts if writer else 0):
        started = time.monotonic()
        try:
            text = writer.write(system, prompt, seed=seed + attempt).strip()
        except Unavailable as exc:
            reason, unavailable = f"language model unavailable: {exc}", True
            break
        result = check(text, basis)
        tried.append({"seed": seed + attempt, "seconds": round(time.monotonic() - started, 1),
                      **result.as_dict()})
        if result.passed:
            return Draft(text, MODEL, seed + attempt, writer.model,
                         {**result.as_dict(), "attempts": tried}, len(tried), False)
        reason = f"no attempt passed the check ({len(tried)} tried)"
    text = facts.fallback(basis)
    calls = len(tried) + (1 if unavailable and writer else 0)
    return Draft(text, TEMPLATE, None, None,
                 {**check(text, basis).as_dict(), "attempts": tried, "fallback": reason,
                  "unavailable": unavailable}, calls, unavailable)


# ── what is due ──────────────────────────────────────────────────────────────


def _when(stamp: str) -> datetime:
    return datetime.fromisoformat(stamp.replace("Z", "+00:00"))


def _next_card(conn: sqlite3.Connection, now: datetime) -> list[sqlite3.Row]:
    """Scheduled bouts of the soonest card that has any, main event first."""
    return conn.execute(
        """SELECT f.fight_id FROM fights f
           WHERE f.status = 'scheduled' AND f.event_id = (
               SELECT e.event_id FROM events e
               WHERE e.status = 'scheduled' AND e.event_date >= ?
                 AND EXISTS (SELECT 1 FROM fights g WHERE g.event_id = e.event_id
                             AND g.status = 'scheduled')
               ORDER BY e.event_date, e.event_id LIMIT 1)
           ORDER BY f.card_position IS NULL, f.card_position, f.fight_id""",
        (now.astimezone(UTC).date().isoformat(),)).fetchall()


def _move_task(conn: sqlite3.Connection, fight_id: int, now: datetime) -> Task | None:
    last = notes.latest(conn, fight_id, MOVE)
    if last and _when(last.created_at) > now - MOVE_EVERY:
        return None
    since = _when(last.basis["move"]["to_at"]) if last else None
    move = facts_basis.detect_move(conn, fight_id, now, since=since)
    if move is None:
        return None
    basis = facts_basis.build(conn, fight_id, now=now, move=move)
    if not (basis["market"] and basis["market"]["firm"]):
        return None
    return Task(fight_id, MOVE, f"price moved {basis['move']['points']} points", basis)


def _preview_task(conn: sqlite3.Connection, fight_id: int, now: datetime) -> Task | None:
    basis = facts_basis.build(conn, fight_id, now=now)
    if basis["model"] is None:
        return None
    last = notes.latest(conn, fight_id, PREVIEW)
    if last is None:
        return Task(fight_id, PREVIEW, "no preview yet", basis)
    if why := facts_basis.stale_reason(last.basis, basis):
        return Task(fight_id, PREVIEW, why, basis)
    if (last.source == TEMPLATE and last.check.get("unavailable")
            and _when(last.created_at) <= now - RETRY_TEMPLATE_AFTER):
        return Task(fight_id, PREVIEW, "second try for a template", basis, retry=True)
    return None


def due(conn: sqlite3.Connection, now: datetime) -> tuple[list[Task], int]:
    """(notes to write in order, bouts on the next card with nothing due)."""
    moves, previews, retries, quiet = [], [], [], 0
    for (fight_id,) in _next_card(conn, now):
        move = _move_task(conn, fight_id, now)
        preview = _preview_task(conn, fight_id, now)
        if move:
            moves.append(move)
        if preview:
            (retries if preview.retry else previews).append(preview)
        if not (move or preview):
            quiet += 1
    return moves + previews + retries, quiet


# ── the pass ─────────────────────────────────────────────────────────────────


def run(conn: sqlite3.Connection, writer: Writer, *, limit: int = DEFAULT_LIMIT,
        now: datetime | None = None) -> AnalyzeReport:
    now = now or datetime.now(UTC)
    report = AnalyzeReport()
    tasks, report.up_to_date = due(conn, now)
    started, reachable = time.monotonic(), True
    seed = int(now.timestamp()) % 2**31
    for index, task in enumerate(tasks):
        if len(report.written) >= limit or time.monotonic() - started > _PASS_BUDGET_S:
            report.left_for_later = len(tasks) - index
            break
        draft = compose(task.basis, writer if reachable else None, seed=seed + index * ATTEMPTS)
        report.model_calls += draft.calls
        if draft.unavailable and reachable:
            reachable = False
            report.notes.append(f"{draft.check['fallback']}; templates for the rest of this pass")
        if task.retry and draft.unavailable:
            continue                             # the template already stored says the same
        with conn:
            note = notes.store(conn, fight_id=task.fight_id, kind=task.kind, basis=task.basis,
                               text=draft.text, source=draft.source, model_tag=draft.model_tag,
                               prompt_version=PROMPT_VERSION, seed=draft.seed, check=draft.check,
                               now=now)
        report.written.append({
            "fight_id": task.fight_id, "bout": facts.bout_name(task.basis), "kind": task.kind,
            "why": task.why, "source": note.source, "attempts": len(draft.check["attempts"]),
            "seconds": round(sum(a["seconds"] for a in draft.check["attempts"]), 1)})
    return report
