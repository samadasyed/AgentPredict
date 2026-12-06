"""Report cards: a card's forecasts scored against its results, and stored.

After a card, every forecaster's last ledger entry before the lock (D-010) is
scored bout by bout. :func:`build` turns one event into a plain dict, a pure
function of the ledger and the recorded results; :func:`store` keeps it as a
revision in ``report_cards``; :func:`grade_due` does both for every event
that is ready. Nothing here writes to the ledger.

Rules, the same ones the scoreboard states:

* the forecast that counts is the last one issued before the lock;
* a bout is graded only if it has a winner: draws, no contests and cancelled
  bouts are listed with the reason and scored for nobody;
* accuracy gives half credit to a forecast of exactly 50%, so it does not
  depend on which fighter was listed first.

A card is ready when none of its bouts is still awaiting a result, or two
days after the event if a bout is stuck (it is then listed as ungraded and a
later result produces a new revision). A changed result never edits a stored
card; it adds a revision.
"""

from __future__ import annotations

import hashlib
import json
import math
import sqlite3
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, timedelta
from itertools import combinations

from agentpredict.forecasting import lock_time
from agentpredict.ledger import canonical_json

__all__ = ["StoredCard", "GradeReport", "build", "store", "latest", "revisions", "index",
           "grade_due", "STUCK_AFTER_DAYS"]

STUCK_AFTER_DAYS = 2
_WHY_NOT = {"draw": "draw", "nc": "no contest"}


@dataclass(frozen=True)
class StoredCard:
    event_id: int
    revision: int
    created_at: str
    body: dict
    sha256: str


@dataclass
class GradeReport:
    cards_stored: list[str] = field(default_factory=list)      # "event name (revision n)"
    unchanged: int = 0
    waiting: list[str] = field(default_factory=list)           # past cards with bouts still open

    def as_dict(self) -> dict:
        return dict(self.__dict__)


def _round(value: float) -> float:
    return round(float(value), 6)


def _counted_forecasts(conn: sqlite3.Connection, event_id: int, lock: str) -> dict[int, list[sqlite3.Row]]:
    """Per bout: each forecaster's last ledger entry issued before the lock."""
    rows = conn.execute(
        """SELECT fc.* FROM forecasts fc JOIN fights f USING (fight_id)
           WHERE f.event_id = ? AND fc.issued_at < ?
           ORDER BY fc.issued_at, fc.forecast_id""", (event_id, lock)).fetchall()
    last: dict[tuple[int, str], sqlite3.Row] = {}
    for row in rows:
        last[(row["fight_id"], row["forecaster"])] = row
    out: dict[int, list[sqlite3.Row]] = {}
    for (fight_id, _), row in sorted(last.items(), key=lambda item: (item[0][0], item[0][1])):
        out.setdefault(fight_id, []).append(row)
    return out


def build(conn: sqlite3.Connection, event_id: int) -> dict | None:
    """The report card for one event, or None if no ledger forecast counts for it."""
    event = conn.execute("SELECT * FROM events WHERE event_id = ?", (event_id,)).fetchone()
    if event is None:
        return None
    lock = lock_time(event["event_date"])
    counted = _counted_forecasts(conn, event_id, lock)
    if not counted:
        return None

    bouts = []
    scores: dict[str, list[dict]] = {}
    for row in conn.execute(
            """SELECT f.*, a.name AS a_name, a.slug AS a_slug, b.name AS b_name, b.slug AS b_slug
               FROM fights f
               JOIN fighters a ON a.fighter_id = f.fighter_a_id
               JOIN fighters b ON b.fighter_id = f.fighter_b_id
               WHERE f.event_id = ?
               ORDER BY f.card_position IS NULL, f.card_position, f.fight_id""", (event_id,)):
        entries = counted.get(row["fight_id"], [])
        if row["status"] == "cancelled" and not entries:
            continue                                   # never forecast, never fought: not on the card
        if row["status"] == "cancelled":
            why_not = "cancelled"
        elif row["status"] != "completed":
            why_not = "no result recorded"
        else:
            why_not = _WHY_NOT.get(row["outcome"])
        graded = why_not is None and row["outcome"] in ("a", "b")
        forecasts = []
        for entry in entries:
            item = {"forecaster": entry["forecaster"], "forecast_id": entry["forecast_id"],
                    "entry_hash": entry["entry_hash"], "issued_at": entry["issued_at"],
                    "prob_a": _round(entry["prob_a"])}
            if graded:
                on_winner = entry["prob_a"] if row["outcome"] == "a" else 1 - entry["prob_a"]
                item |= {"prob_winner": _round(on_winner),
                         "log_loss": _round(-math.log(on_winner)),
                         "brier": _round((1 - on_winner) ** 2),
                         "credit": 0.5 if on_winner == 0.5 else float(on_winner > 0.5)}
                scores.setdefault(entry["forecaster"], []).append({**item, "fight_id": row["fight_id"]})
            forecasts.append(item)
        bouts.append({
            "fight_id": row["fight_id"],
            "a": {"name": row["a_name"], "slug": row["a_slug"]},
            "b": {"name": row["b_name"], "slug": row["b_slug"]},
            "weight_class": row["weight_class"], "status": row["status"],
            "outcome": row["outcome"], "method": row["method"], "end_round": row["end_round"],
            "end_time_s": row["end_time_s"], "graded": graded, "why_not": why_not,
            "forecasts": forecasts,
        })

    forecasters = [{
        "forecaster": name, "bouts": len(items),
        "credit": sum(i["credit"] for i in items),
        "accuracy": _round(sum(i["credit"] for i in items) / len(items)),
        "log_loss": _round(sum(-math.log(i["prob_winner"]) for i in items) / len(items)),
        "brier": _round(sum((1 - i["prob_winner"]) ** 2 for i in items) / len(items)),
    } for name, items in scores.items()]
    forecasters.sort(key=lambda f: (f["log_loss"], f["forecaster"]))

    head_to_head = []
    for first, second in combinations(sorted(scores), 2):
        mine = {i["fight_id"]: i for i in scores[first]}
        theirs = {i["fight_id"]: i for i in scores[second]}
        common = sorted(mine.keys() & theirs.keys())
        if not common:
            continue
        head_to_head.append({
            "first": first, "second": second, "bouts": len(common),
            "first_log_loss": _round(sum(mine[i]["log_loss"] for i in common) / len(common)),
            "second_log_loss": _round(sum(theirs[i]["log_loss"] for i in common) / len(common)),
            "first_closer": sum(mine[i]["prob_winner"] > theirs[i]["prob_winner"] for i in common),
            "second_closer": sum(mine[i]["prob_winner"] < theirs[i]["prob_winner"] for i in common),
        })

    return {
        "event": {"event_id": event_id, "slug": event["slug"], "name": event["name"],
                  "date": event["event_date"]},
        "lock": lock,
        "bouts": bouts,
        "forecasters": forecasters,
        "head_to_head": head_to_head,
    }


def _stored(row: sqlite3.Row) -> StoredCard:
    return StoredCard(row["event_id"], row["revision"], row["created_at"],
                      json.loads(row["body_json"]), row["body_sha256"])


def latest(conn: sqlite3.Connection, event_id: int) -> StoredCard | None:
    row = conn.execute("SELECT * FROM report_cards WHERE event_id = ? ORDER BY revision DESC LIMIT 1",
                       (event_id,)).fetchone()
    return _stored(row) if row else None


def revisions(conn: sqlite3.Connection, event_id: int) -> list[StoredCard]:
    return [_stored(r) for r in conn.execute(
        "SELECT * FROM report_cards WHERE event_id = ? ORDER BY revision", (event_id,))]


def index(conn: sqlite3.Connection) -> list[StoredCard]:
    """The latest revision of every card, newest event first."""
    rows = conn.execute(
        """SELECT c.* FROM report_cards c JOIN events e USING (event_id)
           WHERE c.revision = (SELECT MAX(revision) FROM report_cards WHERE event_id = c.event_id)
           ORDER BY e.event_date DESC, c.event_id DESC""").fetchall()
    return [_stored(r) for r in rows]


def store(conn: sqlite3.Connection, body: dict, *, now: datetime | None = None) -> StoredCard | None:
    """Keep ``body`` as the event's next revision; None if it equals the latest one."""
    text = canonical_json(body)
    digest = hashlib.sha256(text.encode()).hexdigest()
    event_id = body["event"]["event_id"]
    held = latest(conn, event_id)
    if held is not None and held.sha256 == digest:
        return None
    revision = held.revision + 1 if held else 1
    created = (now or datetime.now(UTC)).astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
    conn.execute(
        "INSERT INTO report_cards (event_id, revision, created_at, body_json, body_sha256) "
        "VALUES (?, ?, ?, ?, ?)", (event_id, revision, created, text, digest))
    return StoredCard(event_id, revision, created, body, digest)


def grade_due(conn: sqlite3.Connection, *, now: datetime | None = None) -> GradeReport:
    """Build and store the card of every past event whose results are in."""
    now = now or datetime.now(UTC)
    today: date = now.astimezone(UTC).date()
    report = GradeReport()
    events = conn.execute(
        """SELECT e.event_id, e.name, e.event_date,
                  SUM(f.status = 'scheduled') AS open_bouts
           FROM events e JOIN fights f USING (event_id)
           WHERE e.event_date <= ? AND EXISTS (
               SELECT 1 FROM forecasts fc JOIN fights g USING (fight_id) WHERE g.event_id = e.event_id)
           GROUP BY e.event_id ORDER BY e.event_date""", (today.isoformat(),)).fetchall()
    for event in events:
        stuck = date.fromisoformat(event["event_date"]) + timedelta(days=STUCK_AFTER_DAYS) <= today
        if event["open_bouts"] and not stuck:
            report.waiting.append(event["name"])
            continue
        body = build(conn, event["event_id"])
        if body is None:                               # every entry was issued after the lock
            continue
        with conn:
            card = store(conn, body, now=now)
        if card is None:
            report.unchanged += 1
        else:
            report.cards_stored.append(f"{event['name']} (revision {card.revision})")
    return report
