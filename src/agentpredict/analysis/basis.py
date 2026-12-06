"""The basis of a note: every fact it may use, assembled by code.

A basis is a plain dict, stored with the note as JSON. It holds the two
fighters as the bout page shows them (UFC record, age, measurements, career
rates, last five results), the model's frozen forecast and its factor groups,
the market price and whether it is firm, and for a price move the before and
after. Everything a writer might be tempted to work out is worked out here:
the gap between model and market, who is older and by how much, how many of
the last five were won. The language model was measured getting subtractions
and counts wrong and nothing else (D-012), so it is never asked for one.

Probabilities are stored the way the site prints them (``web.fmt.pct``); a
share of what happened, such as takedown defence, is rounded plainly, because
0% and 100% are real values there. A difference in points is the difference between two printed percentages, so a
reader who subtracts the numbers in a note gets the number the note states;
it can differ by one from the card table's gap column, which rounds after
subtracting.

This module also holds the two rules that decide when a note is due:
:func:`detect_move` and :func:`stale_reason`.
"""

from __future__ import annotations

import json
import sqlite3
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta

from agentpredict.forecasting import MAX_QUOTE_AGE, lock_time
from agentpredict.markets import archive, history
from agentpredict.markets.history import PricePoint
from agentpredict.web import fmt, queries

from .notes import MOVE, PREVIEW

__all__ = ["Move", "build", "detect_move", "stale_reason", "MOVE_POINTS", "MOVE_WINDOW",
           "STALE_POINTS", "MAX_PRICE_AGE", "STOPPAGES"]

MOVE_POINTS = 0.04                       # a price move worth a note
MOVE_WINDOW = timedelta(hours=24)
STALE_POINTS = 0.05                      # a preview is rewritten when its numbers move this far
MAX_PRICE_AGE = timedelta(hours=3)       # a series that stopped earlier says nothing about now
_EPSILON = 1e-9                          # 0.59 - 0.55 is not quite 0.04 in floating point
STOPPAGES = ("KO/TKO", "SUB", "DOC")
_REASONS = {"wide": "the buy and sell prices are far apart", "thin": "little money has traded",
            "one-sided": "there are offers on one side only", "old": "there is no recent price"}

_BOUT_SQL = """
SELECT f.fight_id, f.event_id, f.weight_class, f.gender, f.is_title_fight, f.is_interim_title,
       f.scheduled_rounds, f.status, e.name AS event_name, e.slug AS event_slug, e.event_date,
       a.fighter_id AS a_id, b.fighter_id AS b_id
FROM fights f JOIN events e USING (event_id)
JOIN fighters a ON a.fighter_id = f.fighter_a_id
JOIN fighters b ON b.fighter_id = f.fighter_b_id
WHERE f.fight_id = ?
"""


@dataclass(frozen=True)
class Move:
    """A market price at the start and at the end of the period it moved over."""

    start: PricePoint
    end: PricePoint

    @property
    def change(self) -> float:           # for the bout's fighter A
        return self.end.prob_a - self.start.prob_a


def _stamp(moment: datetime) -> str:
    return moment.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def _pct(prob: float) -> int:
    return int(fmt.pct(prob).rstrip("%"))


def _split(prob_a: float) -> dict:
    """A probability for fighter A as the site prints the two sides."""
    return {"prob_a": round(prob_a, 6), "pct_a": _pct(prob_a), "pct_b": _pct(1 - prob_a)}


# ── when a note is due ───────────────────────────────────────────────────────


def detect_move(conn: sqlite3.Connection, fight_id: int, now: datetime, *,
                since: datetime | None = None) -> Move | None:
    """The bout's price move over the last 24 hours, if it is 4 points or more.

    ``since`` is where the last note about this bout's price left off: a move
    is measured from there when that is later than 24 hours ago, so one jump
    is not reported twice.
    """
    start = max(now - MOVE_WINDOW, since) if since else now - MOVE_WINDOW
    points = [p for p in history.series(conn, fight_id, since=start) if p.at <= now]
    if len(points) < 2 or points[-1].at < now - MAX_PRICE_AGE:
        return None
    move = Move(points[0], points[-1])
    return move if abs(move.change) >= MOVE_POINTS - _EPSILON else None


def stale_reason(written: dict, current: dict) -> str | None:
    """Why a preview written from ``written`` should be rewritten now, or None.

    A firm price appearing where the preview had none also counts: until then
    the note could not say where the market stands.
    """
    if (written["a"]["fighter_id"], written["b"]["fighter_id"]) != (
            current["a"]["fighter_id"], current["b"]["fighter_id"]):
        return "opponent changed"
    old, new = written.get("model"), current.get("model")
    if old and new and abs(new["prob_a"] - old["prob_a"]) >= STALE_POINTS - _EPSILON:
        return "model forecast moved"
    old, new = written.get("market"), current.get("market")
    if new and new["firm"]:
        if not (old and old["firm"]):
            return "a firm market price appeared"
        if abs(new["prob_a"] - old["prob_a"]) >= STALE_POINTS - _EPSILON:
            return "market price moved"
    return None


# ── the two fighters ─────────────────────────────────────────────────────────


def _age(born: str | None, on: str) -> int | None:
    if not born:
        return None
    born_on, day = date.fromisoformat(born[:10]), date.fromisoformat(on)
    return day.year - born_on.year - ((day.month, day.day) < (born_on.month, born_on.day))


def _career(conn: sqlite3.Connection, fighter_id: int) -> dict | None:
    stats = queries.career_stats(conn, fighter_id)
    if stats is None:
        return None

    def rate(key: str) -> float | None:
        return None if stats[key] is None else round(stats[key], 2)

    def share(key: str) -> int | None:      # a share of what happened, so 0 and 100 are possible
        return None if stats[key] is None else round(stats[key] * 100)

    return {
        "bouts": stats["fights"],
        "strikes_landed_per_min": rate("sig_per_min"),
        "strikes_absorbed_per_min": rate("sig_absorbed_per_min"),
        "strike_accuracy_pct": share("sig_accuracy"),
        "takedowns_per_15_min": rate("td_per_15"),
        "takedown_defence_pct": share("td_defence") if stats["td_faced"] else None,
        "takedowns_faced": stats["td_faced"] or 0,
    }


def _fighter(conn: sqlite3.Connection, fighter_id: int, event_date: str) -> dict:
    """One corner, as the bout page shows it: UFC bouts before this card only."""
    row = conn.execute("SELECT * FROM fighters WHERE fighter_id = ?", (fighter_id,)).fetchone()
    bouts = conn.execute(
        """SELECT e.event_date, f.outcome, f.method, f.end_round,
                  f.fighter_a_id = ? AS is_a, o.name AS opponent
           FROM fights f JOIN events e USING (event_id)
           JOIN fighters o ON o.fighter_id = CASE WHEN f.fighter_a_id = ? THEN f.fighter_b_id
                                                  ELSE f.fighter_a_id END
           WHERE (f.fighter_a_id = ? OR f.fighter_b_id = ?) AND f.status = 'completed'
             AND e.event_date < ?
           ORDER BY e.event_date DESC, f.fight_id DESC""",
        (fighter_id, fighter_id, fighter_id, fighter_id, event_date)).fetchall()

    def result(bout: sqlite3.Row) -> str:
        if bout["outcome"] in ("draw", "nc"):
            return bout["outcome"]
        return "win" if (bout["outcome"] == "a") == bool(bout["is_a"]) else "loss"

    results = [result(b) for b in bouts]
    last = [{"date": b["event_date"], "result": r, "opponent": b["opponent"],
             "method": b["method"], "round": b["end_round"]}
            for b, r in zip(bouts[:5], results, strict=False)]
    return {
        "fighter_id": fighter_id, "name": row["name"], "slug": row["slug"],
        "record": {"wins": results.count("win"), "losses": results.count("loss"),
                   "draws": results.count("draw"), "no_contests": results.count("nc")},
        "age": _age(row["date_of_birth"], event_date),
        "height_in": row["height_in"], "reach_in": row["reach_in"], "stance": row["stance"],
        "career": _career(conn, fighter_id),
        "last_five": last,
        "recent": {
            "bouts": len(last),
            "wins": sum(b["result"] == "win" for b in last),
            "losses": sum(b["result"] == "loss" for b in last),
            "wins_by_stoppage": sum(b["result"] == "win" and b["method"] in STOPPAGES
                                    for b in last),
            "losses_by_stoppage": sum(b["result"] == "loss" and b["method"] in STOPPAGES
                                      for b in last),
        },
    }


def _edge(a: dict, b: dict, key: str, unit: str) -> dict | None:
    """Who has more of a measurement and by how much; None when unknown or equal."""
    if a[key] is None or b[key] is None or a[key] == b[key]:
        return None
    more, less = (a, b) if a[key] > b[key] else (b, a)
    difference = more[key] - less[key]
    return {"fighter": more["name"],
            unit: int(difference) if float(difference).is_integer() else round(difference, 1)}


# ── forecast, market, move ───────────────────────────────────────────────────


def _model(conn: sqlite3.Connection, bout: sqlite3.Row, names: dict[str, str]) -> dict | None:
    """The model's latest ledger entry before the lock, with its factor groups."""
    entry = conn.execute(
        """SELECT forecaster, issued_at, prob_a, entry_hash FROM forecasts
           WHERE fight_id = ? AND forecaster LIKE 'model/%' AND issued_at < ?
           ORDER BY issued_at DESC, forecast_id DESC LIMIT 1""",
        (bout["fight_id"], lock_time(bout["event_date"]))).fetchone()
    if entry is None:
        return None
    factors = [{"name": f.name, "favours": names.get(f.favours), "points": round(f.points)}
               for f in queries.model_factors(conn, bout)]
    return {"forecaster": entry["forecaster"], "issued_at": entry["issued_at"],
            "entry_hash": entry["entry_hash"], **_split(entry["prob_a"]),
            "favours": _favoured(entry["prob_a"], names), "factors": factors}


def _favoured(prob_a: float, names: dict[str, str]) -> str | None:
    """The name on the favoured side, or None when the site would print 50% each."""
    if _pct(prob_a) == _pct(1 - prob_a):
        return None
    return names["a"] if prob_a > 0.5 else names["b"]


def _market(conn: sqlite3.Connection, fight_id: int, now: datetime,
            names: dict[str, str]) -> dict | None:
    view = archive.market_view(conn, fight_id, as_of=_stamp(now))
    if view is None or view.prob_a is None or not 0 < view.prob_a < 1:
        return None
    fresh = view.observed_at >= _stamp(now - MAX_QUOTE_AGE)
    reason = view.reason if fresh else "old"
    return {"venue": view.venue, "observed_at": view.observed_at, **_split(view.prob_a),
            "firm": view.firm and fresh, "why_not_firm": _REASONS.get(reason, reason),
            "favours": _favoured(view.prob_a, names)}


def _gap(model: dict | None, market_prob_a: float | None, names: dict[str, str]) -> dict | None:
    """How far the model stands from a market price, and on whose side."""
    if model is None or market_prob_a is None:
        return None
    difference = model["pct_a"] - _pct(market_prob_a)
    return {"points": abs(difference),
            "model_higher_on": None if difference == 0 else names["a" if difference > 0 else "b"]}


def _opponent_changes(conn: sqlite3.Connection, bout: sqlite3.Row, names: dict[str, str]
                      ) -> list[dict]:
    """Cancelled bouts on this card that had one of these two fighters in them.

    An opponent change reaches us as a cancelled bout and a new one, so this
    is the one cause of a price move our own data can show.
    """
    mine = {bout["a_id"]: names["a"], bout["b_id"]: names["b"]}
    rows = conn.execute(
        """SELECT f.fighter_a_id, f.fighter_b_id, f.updated_at, a.name AS a_name, b.name AS b_name
           FROM fights f JOIN fighters a ON a.fighter_id = f.fighter_a_id
           JOIN fighters b ON b.fighter_id = f.fighter_b_id
           WHERE f.event_id = ? AND f.status = 'cancelled' AND f.fight_id <> ?
           ORDER BY f.updated_at, f.fight_id""", (bout["event_id"], bout["fight_id"])).fetchall()
    changes = []
    for row in rows:
        stayed = {row["fighter_a_id"], row["fighter_b_id"]} & mine.keys()
        if len(stayed) != 1:
            continue
        fighter_id = stayed.pop()
        left = row["b_name"] if row["fighter_a_id"] == fighter_id else row["a_name"]
        changes.append({"fighter": mine[fighter_id], "was_to_face": left,
                        "recorded_at": row["updated_at"]})
    return changes


def _move(move: Move, names: dict[str, str], changes: list[dict]) -> dict:
    """The move told from the side of the fighter whose price rose."""
    rose_a = move.change > 0
    start, end = ((move.start.prob_a, move.end.prob_a) if rose_a
                  else (1 - move.start.prob_a, 1 - move.end.prob_a))
    from_at, to_at = _stamp(move.start.at), _stamp(move.end.at)
    hours = max(1, round((move.end.at - move.start.at).total_seconds() / 3600))
    during = [c for c in changes if from_at <= c["recorded_at"] <= to_at]
    return {"fighter": names["a" if rose_a else "b"], "other": names["b" if rose_a else "a"],
            "from_pct": _pct(start), "to_pct": _pct(end), "points": _pct(end) - _pct(start),
            "hours": hours, "from_at": from_at, "to_at": to_at,
            "from_prob_a": round(move.start.prob_a, 6), "to_prob_a": round(move.end.prob_a, 6),
            "cause": during[-1] if during else None}


# ── the whole thing ──────────────────────────────────────────────────────────


def build(conn: sqlite3.Connection, fight_id: int, *, now: datetime | None = None,
          move: Move | None = None) -> dict | None:
    """Every fact for a note about one bout; a price-move note when ``move`` is given."""
    now = now or datetime.now(UTC)
    bout = conn.execute(_BOUT_SQL, (fight_id,)).fetchone()
    if bout is None:
        return None
    a = _fighter(conn, bout["a_id"], bout["event_date"])
    b = _fighter(conn, bout["b_id"], bout["event_date"])
    names = {"a": a["name"], "b": b["name"]}
    model = _model(conn, bout, names)
    market = _market(conn, fight_id, now, names)
    changes = _opponent_changes(conn, bout, names)
    # A move note compares the model with the price the move ended at, so that it
    # quotes one current price, not two that differ by a rounding.
    against = move.end.prob_a if move else (market["prob_a"] if market and market["firm"] else None)
    basis = {
        "kind": MOVE if move else PREVIEW,
        "built_at": _stamp(now),
        "event": {"name": bout["event_name"], "slug": bout["event_slug"],
                  "date": bout["event_date"]},
        "bout": {"fight_id": fight_id, "weight_class": bout["weight_class"],
                 "gender": bout["gender"],
                 "title_fight": bool(bout["is_title_fight"]),
                 "interim_title": bool(bout["is_interim_title"]),
                 "rounds": bout["scheduled_rounds"]},
        "a": a, "b": b,
        "edges": {"age": _edge(a, b, "age", "years"), "reach": _edge(a, b, "reach_in", "inches"),
                  "height": _edge(a, b, "height_in", "inches")},
        "model": model, "market": market, "gap": _gap(model, against, names),
        "opponent_changes": changes,
    }
    if move:
        basis["move"] = _move(move, names, changes)
    return json.loads(json.dumps(basis))        # plain JSON types only, as it will be stored
