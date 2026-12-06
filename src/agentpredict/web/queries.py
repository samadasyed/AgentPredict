"""Read-only queries behind the pages. Each returns plain rows or small dataclasses."""

from __future__ import annotations

import json
import math
import sqlite3
from dataclasses import dataclass
from datetime import date, datetime

from agentpredict.forecasting import LOCK_TIME, lock_time
from agentpredict.ingest.identity import name_key
from agentpredict.markets import archive
from agentpredict.markets import history as price_history

from .ratings import FALLBACK_KEY

__all__ = ["BoutLine", "ForecastLine", "Record"]


_BOUT_SQL = """
SELECT f.fight_id, f.event_id, f.card_position, f.weight_class, f.is_title_fight,
       f.is_interim_title, f.scheduled_rounds, f.status, f.outcome, f.method, f.method_detail,
       f.end_round, f.end_time_s, f.referee,
       e.slug AS event_slug, e.name AS event_name, e.event_date, e.location,
       e.status AS event_status,
       a.fighter_id AS a_id, a.slug AS a_slug, a.name AS a_name,
       b.fighter_id AS b_id, b.slug AS b_slug, b.name AS b_name
FROM fights f
JOIN events e USING (event_id)
JOIN fighters a ON a.fighter_id = f.fighter_a_id
JOIN fighters b ON b.fighter_id = f.fighter_b_id
"""


@dataclass(frozen=True)
class ForecastLine:
    """One forecaster's probability for fighter A of a bout."""

    key: str                 # 'model/…' | 'market/polymarket' | 'rating/glicko'
    label: str
    prob_a: float | None
    as_of: str | None        # ISO time the number was issued or observed
    frozen: bool             # True when it comes from the ledger
    firm: bool = True        # False for a market quote that fails the quality rule
    note: str | None = None
    entry_hash: str | None = None
    link: str | None = None


@dataclass(frozen=True)
class BoutLine:
    row: sqlite3.Row
    forecasts: tuple[ForecastLine, ...]

    def __getattr__(self, name: str):
        try:
            return self.row[name]
        except (IndexError, KeyError) as exc:
            raise AttributeError(name) from exc

    @property
    def url(self) -> str:
        return f"/events/{self.row['event_slug']}/{self.row['a_slug']}-vs-{self.row['b_slug']}"

    @property
    def winner(self) -> str | None:
        return {"a": "a", "b": "b"}.get(self.row["outcome"])

    def forecast(self, prefix: str) -> ForecastLine | None:
        return next((f for f in self.forecasts if f.key.startswith(prefix)), None)

    @property
    def headline(self) -> ForecastLine | None:
        """The number to lead with: the model if frozen, else the rating estimate."""
        return self.forecast("model/") or self.forecast("rating/")

    @property
    def market(self) -> ForecastLine | None:
        return self.forecast("market/")


@dataclass(frozen=True)
class Record:
    wins: int = 0
    losses: int = 0
    draws: int = 0
    no_contests: int = 0

    def __str__(self) -> str:
        text = f"{self.wins}–{self.losses}–{self.draws}"
        return f"{text} ({self.no_contests} NC)" if self.no_contests else text


# ── forecasts ────────────────────────────────────────────────────────────────

MODEL_NAME = "In-House AI Model"      # what the site calls our own statistical model
_FORECASTER_LABELS = {"market/polymarket": "Polymarket", FALLBACK_KEY: "Ratings only",
                      "model/logistic-v1": MODEL_NAME}


def _label(forecaster: str) -> str:
    if forecaster in _FORECASTER_LABELS:
        return _FORECASTER_LABELS[forecaster]
    kind, _, name = forecaster.partition("/")
    return f"{MODEL_NAME} ({name})" if kind == "model" else forecaster


def forecast_lines(conn: sqlite3.Connection, ratings, row: sqlite3.Row) -> tuple[ForecastLine, ...]:
    """Every probability we can show for a bout, most authoritative first."""
    lines: list[ForecastLine] = []
    lock = row["event_date"] + LOCK_TIME
    ledger = conn.execute(
        """SELECT forecaster, prob_a, issued_at, entry_hash FROM forecasts
           WHERE fight_id = ? AND issued_at < ?
           ORDER BY issued_at DESC, forecast_id DESC""",
        (row["fight_id"], lock),
    ).fetchall()
    seen: set[str] = set()
    for entry in ledger:                      # latest entry per forecaster
        if entry["forecaster"] in seen:
            continue
        seen.add(entry["forecaster"])
        lines.append(ForecastLine(entry["forecaster"], _label(entry["forecaster"]),
                                  entry["prob_a"], entry["issued_at"], frozen=True,
                                  entry_hash=entry["entry_hash"]))

    if "market/polymarket" not in seen and row["status"] == "scheduled":
        view = archive.market_view(conn, row["fight_id"])
        if view is not None and view.prob_a is not None:
            note = {"wide": "wide spread", "thin": "little traded"}.get(view.reason or "")
            lines.append(ForecastLine(
                "market/polymarket", "Polymarket", view.prob_a, view.observed_at, frozen=False,
                firm=view.firm, note=note,
                link=f"https://polymarket.com/event/{view.venue_slug}" if view.venue_slug else None))

    if not any(line.key.startswith("model/") for line in lines) and row["status"] == "scheduled":
        lines.append(ForecastLine(FALLBACK_KEY, _label(FALLBACK_KEY),
                                  ratings.predict(row["a_id"], row["b_id"]), None, frozen=False,
                                  note="from ratings alone"))
    order = {"model": 0, "rating": 1, "market": 2}
    lines.sort(key=lambda line: order.get(line.key.split("/")[0], 3))
    return tuple(lines)


@dataclass(frozen=True)
class FactorLine:
    """One group of the model's inputs and which way it pushed the forecast."""

    name: str
    log_odds: float          # signed from fighter A's side
    favours: str             # 'a' | 'b' | 'neither'
    points: float            # what it is worth alone from an even fight, in percentage points


def model_factors(conn: sqlite3.Connection, row: sqlite3.Row) -> list[FactorLine]:
    """Factor groups stored with the model's latest ledger entry before the lock."""
    entry = conn.execute(
        """SELECT detail_json FROM forecasts
           WHERE fight_id = ? AND forecaster LIKE 'model/%' AND issued_at < ?
           ORDER BY issued_at DESC, forecast_id DESC LIMIT 1""",
        (row["fight_id"], row["event_date"] + LOCK_TIME)).fetchone()
    if entry is None:
        return []
    factors = json.loads(entry["detail_json"]).get("factors") or {}
    lines = []
    for name, value in factors.items():
        if not isinstance(value, int | float):
            continue
        points = (1 / (1 + math.exp(-abs(value))) - 0.5) * 100
        favours = "neither" if points < 0.5 else ("a" if value > 0 else "b")
        lines.append(FactorLine(name, float(value), favours, points))
    lines.sort(key=lambda line: -abs(line.log_odds))
    return lines


def _bouts(conn, ratings, where: str, params: tuple, order: str) -> list[BoutLine]:
    rows = conn.execute(f"{_BOUT_SQL} WHERE {where} ORDER BY {order}", params).fetchall()
    return [BoutLine(row, forecast_lines(conn, ratings, row)) for row in rows]


# ── events ───────────────────────────────────────────────────────────────────


def next_event(conn: sqlite3.Connection, today: date) -> sqlite3.Row | None:
    """The soonest scheduled event that has at least one bout announced."""
    return conn.execute(
        """SELECT e.* FROM events e
           WHERE e.status = 'scheduled' AND e.event_date >= ?
             AND EXISTS (SELECT 1 FROM fights f WHERE f.event_id = e.event_id
                         AND f.status = 'scheduled')
           ORDER BY e.event_date LIMIT 1""", (today.isoformat(),)).fetchone()


def upcoming_events(conn: sqlite3.Connection, today: date) -> list[sqlite3.Row]:
    return conn.execute(
        """SELECT e.*, (SELECT COUNT(*) FROM fights f WHERE f.event_id = e.event_id
                         AND f.status = 'scheduled') AS bouts,
                  (SELECT a.name || ' vs. ' || b.name FROM fights f
                     JOIN fighters a ON a.fighter_id = f.fighter_a_id
                     JOIN fighters b ON b.fighter_id = f.fighter_b_id
                    WHERE f.event_id = e.event_id AND f.status = 'scheduled'
                    ORDER BY f.card_position LIMIT 1) AS headliner
           FROM events e WHERE e.status = 'scheduled' AND e.event_date >= ?
           ORDER BY e.event_date""", (today.isoformat(),)).fetchall()


def past_events(conn: sqlite3.Connection, *, year: int | None = None,
                limit: int | None = None) -> list[sqlite3.Row]:
    return conn.execute(
        """SELECT e.*, (SELECT COUNT(*) FROM fights f WHERE f.event_id = e.event_id
                         AND f.status = 'completed') AS bouts
           FROM events e
           WHERE e.status = 'completed' AND (? IS NULL OR substr(e.event_date, 1, 4) = ?)
           ORDER BY e.event_date DESC, e.event_id DESC LIMIT ?""",
        (year, str(year) if year else None, limit if limit is not None else -1)).fetchall()


def event_years(conn: sqlite3.Connection) -> list[int]:
    return [int(r[0]) for r in conn.execute(
        "SELECT DISTINCT substr(event_date, 1, 4) FROM events WHERE status = 'completed' "
        "ORDER BY 1 DESC")]


def event_by_slug(conn: sqlite3.Connection, slug: str) -> sqlite3.Row | None:
    return conn.execute("SELECT * FROM events WHERE slug = ?", (slug,)).fetchone()


def event_bouts(conn, ratings, event_id: int) -> list[BoutLine]:
    return _bouts(conn, ratings, "f.event_id = ? AND f.status <> 'cancelled'", (event_id,),
                  "f.card_position IS NULL, f.card_position, f.fight_id")


def cancelled_bouts(conn, ratings, event_id: int) -> list[BoutLine]:
    return _bouts(conn, ratings, "f.event_id = ? AND f.status = 'cancelled'", (event_id,),
                  "f.fight_id")


def bout_by_slugs(conn, ratings, event_slug: str, pair: str) -> tuple[BoutLine | None, bool]:
    """Find a bout by '<a>-vs-<b>'; the flag says the URL had the fighters reversed."""
    for bout in _bouts(conn, ratings, "e.slug = ?", (event_slug,), "f.status = 'cancelled', f.fight_id"):
        if pair == f"{bout.a_slug}-vs-{bout.b_slug}":
            return bout, False
        if pair == f"{bout.b_slug}-vs-{bout.a_slug}":
            return bout, True
    return None, False


def previous_meetings(conn, ratings, bout: BoutLine) -> list[BoutLine]:
    return _bouts(
        conn, ratings,
        "f.status = 'completed' AND f.fight_id <> ? AND "
        "((f.fighter_a_id = ? AND f.fighter_b_id = ?) OR (f.fighter_a_id = ? AND f.fighter_b_id = ?))",
        (bout.fight_id, bout.a_id, bout.b_id, bout.b_id, bout.a_id), "e.event_date DESC")


# ── fighters ─────────────────────────────────────────────────────────────────


def fighter_by_slug(conn: sqlite3.Connection, slug: str) -> sqlite3.Row | None:
    return conn.execute("SELECT * FROM fighters WHERE slug = ?", (slug,)).fetchone()


def fighter_bouts(conn, ratings, fighter_id: int, *, limit: int | None = None) -> list[BoutLine]:
    bouts = _bouts(conn, ratings,
                   "(f.fighter_a_id = ? OR f.fighter_b_id = ?) AND f.status <> 'cancelled'",
                   (fighter_id, fighter_id), "e.event_date DESC, f.fight_id DESC")
    return bouts[:limit] if limit else bouts


def record_of(bouts: list[BoutLine], fighter_id: int) -> Record:
    wins = losses = draws = ncs = 0
    for bout in bouts:
        if bout.status != "completed":
            continue
        side = "a" if bout.a_id == fighter_id else "b"
        if bout.outcome == "draw":
            draws += 1
        elif bout.outcome == "nc":
            ncs += 1
        elif bout.outcome == side:
            wins += 1
        else:
            losses += 1
    return Record(wins, losses, draws, ncs)


def career_stats(conn: sqlite3.Connection, fighter_id: int) -> dict | None:
    """Career totals from per-round statistics, with the sample they rest on."""
    row = conn.execute(
        """SELECT COUNT(DISTINCT s.fight_id) AS fights, SUM(s.sig_landed) AS sig_landed,
                  SUM(s.sig_attempted) AS sig_attempted, SUM(s.td_landed) AS td_landed,
                  SUM(s.td_attempted) AS td_attempted, SUM(s.knockdowns) AS knockdowns,
                  SUM(s.sub_attempts) AS sub_attempts, SUM(s.control_s) AS control_s
           FROM fight_round_stats s WHERE s.fighter_id = ?""", (fighter_id,)).fetchone()
    if not row["fights"]:
        return None
    against = conn.execute(
        """SELECT SUM(o.sig_landed) AS sig_absorbed, SUM(o.sig_attempted) AS sig_faced,
                  SUM(o.td_landed) AS td_conceded, SUM(o.td_attempted) AS td_faced
           FROM fight_round_stats s
           JOIN fight_round_stats o ON o.fight_id = s.fight_id AND o.round = s.round
                                   AND o.fighter_id <> s.fighter_id
           WHERE s.fighter_id = ?""", (fighter_id,)).fetchone()
    seconds = conn.execute(
        """SELECT SUM(f.duration_s) FROM fights f
           WHERE f.fight_id IN (SELECT DISTINCT fight_id FROM fight_round_stats
                                WHERE fighter_id = ?)""", (fighter_id,)).fetchone()[0] or 0
    minutes = seconds / 60 if seconds else None

    def rate(total, per: float = 1.0):
        return None if not minutes or total is None else total / minutes * per

    def share(part, whole):
        return None if not whole else part / whole

    return {
        "fights": row["fights"], "minutes": minutes,
        "sig_per_min": rate(row["sig_landed"]),
        "sig_absorbed_per_min": rate(against["sig_absorbed"]),
        "sig_accuracy": share(row["sig_landed"], row["sig_attempted"]),
        "sig_defence": None if not against["sig_faced"] else
        1 - against["sig_absorbed"] / against["sig_faced"],
        "td_per_15": rate(row["td_landed"], 15),
        "td_accuracy": share(row["td_landed"], row["td_attempted"]),
        "td_attempts": row["td_attempted"],
        "td_defence": None if not against["td_faced"] else
        1 - against["td_conceded"] / against["td_faced"],
        "td_faced": against["td_faced"],
        "sub_per_15": rate(row["sub_attempts"], 15),
        "knockdowns": row["knockdowns"],
        "control_share": None if not seconds or row["control_s"] is None
        else row["control_s"] / seconds,
    }


def price_lines(conn: sqlite3.Connection, fight_id: int, event_date: str
                ) -> tuple[list[tuple[datetime, float]], list[tuple[datetime, float]], str]:
    """For the price chart: the market's series for fighter A, every model forecast issued
    before the lock (oldest first), and the model's label."""
    market = [(p.at, p.prob_a) for p in price_history.series(conn, fight_id)]
    lock = lock_time(event_date)
    rows = conn.execute(
        """SELECT forecaster, issued_at, prob_a FROM forecasts
           WHERE fight_id = ? AND forecaster LIKE 'model/%' AND issued_at < ?
           ORDER BY issued_at, forecast_id""", (fight_id, lock)).fetchall()
    latest = rows[-1]["forecaster"] if rows else None
    model = [(datetime.fromisoformat(r["issued_at"].replace("Z", "+00:00")), r["prob_a"])
             for r in rows if r["forecaster"] == latest]
    return market, model, _label(latest) if latest else MODEL_NAME


def market_trends(conn: sqlite3.Connection, fight_ids: list[int], since: datetime
                  ) -> dict[int, list[tuple[datetime, float]]]:
    """Fighter A's market price since ``since`` for each bout that has a series."""
    return {fight_id: points for fight_id in fight_ids
            if len(points := [(p.at, p.prob_a) for p in
                              price_history.series(conn, fight_id, since=since)]) >= 2}


@dataclass(frozen=True)
class IndexedFighter:
    slug: str
    name: str
    nickname: str | None
    letter: str                 # first letter of the family name, lower case; '#' if none
    sort_key: str
    wins: int
    losses: int
    draws: int
    no_contests: int
    last_fought: str | None
    next_bout: str | None


def fighter_index(conn: sqlite3.Connection) -> list[IndexedFighter]:
    """Every fighter with a bout on record, ordered by family name, with their UFC record."""
    rows = conn.execute(
        """WITH p AS (
               SELECT fighter_a_id AS fighter_id, event_id, status, outcome,
                      outcome = 'a' AS won, outcome = 'b' AS lost FROM fights
               UNION ALL
               SELECT fighter_b_id, event_id, status, outcome, outcome = 'b', outcome = 'a' FROM fights)
           SELECT f.slug, f.name, f.nickname, f.name_key,
                  SUM(p.status = 'completed' AND p.won) AS wins,
                  SUM(p.status = 'completed' AND p.lost) AS losses,
                  SUM(p.status = 'completed' AND p.outcome = 'draw') AS draws,
                  SUM(p.status = 'completed' AND p.outcome = 'nc') AS no_contests,
                  MAX(CASE WHEN p.status = 'completed' THEN e.event_date END) AS last_fought,
                  MIN(CASE WHEN p.status = 'scheduled' THEN e.event_date END) AS next_bout
           FROM fighters f JOIN p USING (fighter_id) JOIN events e USING (event_id)
           WHERE p.status <> 'cancelled'
           GROUP BY f.fighter_id""").fetchall()
    out = []
    for r in rows:
        tokens = (r["name_key"] or name_key(r["name"])).split()
        family = tokens[-1] if tokens else ""
        letter = family[0] if family[:1].isalpha() else "#"
        out.append(IndexedFighter(
            r["slug"], r["name"], r["nickname"], letter, f"{family} {' '.join(tokens[:-1])}",
            r["wins"] or 0, r["losses"] or 0, r["draws"] or 0, r["no_contests"] or 0,
            r["last_fought"], r["next_bout"]))
    out.sort(key=lambda f: (f.sort_key, f.slug))
    return out


def fighters_by_ids(conn: sqlite3.Connection, ids: list[int]) -> dict[int, sqlite3.Row]:
    if not ids:
        return {}
    marks = ",".join("?" * len(ids))
    return {r["fighter_id"]: r for r in conn.execute(
        f"SELECT * FROM fighters WHERE fighter_id IN ({marks})", ids)}


def search(conn: sqlite3.Connection, text: str, *, limit: int = 30) -> dict[str, list]:
    key = name_key(text)
    if len(key) < 2:
        return {"fighters": [], "events": []}
    like = f"%{key}%"
    fighters = conn.execute(
        """SELECT f.slug, f.name, f.nickname,
                  (SELECT COUNT(*) FROM fights x WHERE x.status = 'completed'
                     AND (x.fighter_a_id = f.fighter_id OR x.fighter_b_id = f.fighter_id)) AS bouts
           FROM fighters f WHERE f.name_key LIKE ? OR lower(f.nickname) LIKE ?
           ORDER BY (f.name_key LIKE ?) DESC, bouts DESC, f.name LIMIT ?""",
        (like, like, f"{key}%", limit)).fetchall()
    events = conn.execute(
        "SELECT slug, name, event_date, status FROM events WHERE lower(name) LIKE ? "
        "ORDER BY event_date DESC LIMIT ?", (f"%{text.strip().lower()}%", limit)).fetchall()
    return {"fighters": fighters, "events": events}


# ── scoreboard ───────────────────────────────────────────────────────────────


def graded_forecasts(conn: sqlite3.Connection) -> dict[str, list[tuple[float, int, int]]]:
    """Per forecaster: (prob_a, a_won, event_id) for each decided bout it forecast.

    One forecast per bout counts — the last issued before the lock time — and
    draws, no contests and cancelled bouts are excluded for every forecaster.
    """
    rows = conn.execute(
        f"""SELECT fc.forecaster, fc.prob_a, f.outcome, f.event_id, fc.fight_id
            FROM forecasts fc
            JOIN fights f USING (fight_id) JOIN events e USING (event_id)
            WHERE f.status = 'completed' AND f.outcome IN ('a', 'b')
              AND fc.issued_at < e.event_date || '{LOCK_TIME}'
            ORDER BY fc.issued_at, fc.forecast_id""").fetchall()
    latest: dict[tuple[str, int], tuple[float, int, int]] = {}
    for r in rows:
        latest[(r["forecaster"], r["fight_id"])] = (r["prob_a"], int(r["outcome"] == "a"),
                                                    r["event_id"])
    out: dict[str, list[tuple[float, int, int]]] = {}
    for (forecaster, _), item in latest.items():
        out.setdefault(forecaster, []).append(item)
    return out


def ledger_summary(conn: sqlite3.Connection) -> sqlite3.Row:
    return conn.execute(
        """SELECT COUNT(*) AS entries, COUNT(DISTINCT fight_id) AS bouts,
                  MIN(issued_at) AS first_at, MAX(issued_at) AS last_at,
                  (SELECT entry_hash FROM forecasts ORDER BY forecast_id DESC LIMIT 1) AS head
           FROM forecasts""").fetchone()


def ledger_entries(conn: sqlite3.Connection, *, limit: int = 200) -> list[sqlite3.Row]:
    return conn.execute(
        """SELECT fc.*, e.slug AS event_slug, e.name AS event_name, e.event_date,
                  a.name AS a_name, a.slug AS a_slug, b.name AS b_name, b.slug AS b_slug
           FROM forecasts fc JOIN fights f USING (fight_id) JOIN events e USING (event_id)
           JOIN fighters a ON a.fighter_id = f.fighter_a_id
           JOIN fighters b ON b.fighter_id = f.fighter_b_id
           ORDER BY fc.forecast_id DESC LIMIT ?""", (limit,)).fetchall()


def ledger_export(conn: sqlite3.Connection):
    """Every ledger entry, oldest first, as JSON lines anyone can re-hash.

    ``prob_a`` is written as the six-decimal string the hash covers; ``bout``
    is context for readers and is not part of the hash.
    """
    rows = conn.execute(
        """SELECT fc.*, e.slug AS event_slug, e.event_date, a.name AS a_name, b.name AS b_name
           FROM forecasts fc JOIN fights f USING (fight_id) JOIN events e USING (event_id)
           JOIN fighters a ON a.fighter_id = f.fighter_a_id
           JOIN fighters b ON b.fighter_id = f.fighter_b_id
           ORDER BY fc.forecast_id""")
    for row in rows:
        yield json.dumps({
            "forecast_id": row["forecast_id"], "issued_at": row["issued_at"],
            "forecaster": row["forecaster"], "fight_id": row["fight_id"],
            "prob_a": f"{row['prob_a']:.6f}", "detail": json.loads(row["detail_json"]),
            "prev_hash": row["prev_hash"], "entry_hash": row["entry_hash"],
            "bout": {"event": row["event_slug"], "event_date": row["event_date"],
                     "fighter_a": row["a_name"], "fighter_b": row["b_name"]},
        }, ensure_ascii=False) + "\n"


def counts(conn: sqlite3.Connection) -> sqlite3.Row:
    return conn.execute(
        """SELECT (SELECT COUNT(*) FROM fighters) AS fighters,
                  (SELECT COUNT(*) FROM events WHERE status = 'completed') AS events,
                  (SELECT COUNT(*) FROM fights WHERE status = 'completed') AS fights,
                  (SELECT MIN(event_date) FROM events) AS first_date,
                  (SELECT MAX(event_date) FROM events WHERE status = 'completed') AS last_date,
                  (SELECT MAX(observed_at) FROM market_snapshots) AS market_as_of""").fetchone()


# ── backtest record ──────────────────────────────────────────────────────────


@dataclass(frozen=True)
class BacktestRow:
    label: str
    n: int
    log_loss: float
    accuracy: float


@dataclass(frozen=True)
class BacktestWindow:
    title: str
    first: date
    last: date
    all_bouts: list[BacktestRow]          # every scored bout
    priced: list[BacktestRow]             # only bouts with a closing price, same set for all
    calibration: list                     # CalibrationBin, the production model


def backtest_record(conn: sqlite3.Connection) -> list[BacktestWindow]:
    """The walk-forward test of the production model, from ``backtest_forecasts``.

    Every forecast in that table was made by a model fitted only on earlier
    bouts. The first window is where the model was designed; the second was
    scored once, after the design was fixed.
    """
    from agentpredict.evaluation import metrics
    from agentpredict.modeling import lineup

    models = {lineup.PRODUCTION_MODEL: MODEL_NAME, "model/glicko": "Ratings only",
              lineup.MARKET: "Betting odds at fight time"}
    rows = conn.execute(
        f"""SELECT b.model, b.prob_a, b.fight_id, e.event_date, f.outcome
            FROM backtest_forecasts b
            JOIN fights f USING (fight_id) JOIN events e USING (event_id)
            WHERE f.status = 'completed' AND f.outcome IN ('a', 'b')
              AND b.model IN ({", ".join("?" * len(models))})""", tuple(models)).fetchall()
    windows = []
    for title, first, last in (
            ("Development", lineup.SCORE_FROM, lineup.BLIND_FROM),
            ("Blind test", lineup.BLIND_FROM, lineup.BLIND_THROUGH)):
        inside = [r for r in rows
                  if first.isoformat() <= r["event_date"]
                  and (r["event_date"] < last.isoformat() if title == "Development"
                       else r["event_date"] <= last.isoformat())]
        by_model: dict[str, dict[int, tuple[float, int]]] = {}
        for r in inside:
            by_model.setdefault(r["model"], {})[r["fight_id"]] = (
                r["prob_a"], int(r["outcome"] == "a"))
        priced_ids = set(by_model.get(lineup.MARKET, {}))

        def score(model: str, only: set[int] | None, by_model=by_model) -> BacktestRow | None:
            items = [v for k, v in by_model.get(model, {}).items() if only is None or k in only]
            if not items:
                return None
            p, y = [i[0] for i in items], [i[1] for i in items]
            return BacktestRow(models[model], len(items), metrics.log_loss(y, p),
                               metrics.accuracy(y, p))

        everything = [score(m, None) for m in (lineup.PRODUCTION_MODEL, "model/glicko")]
        priced = [score(m, priced_ids) for m in (lineup.MARKET, lineup.PRODUCTION_MODEL)]
        production = by_model.get(lineup.PRODUCTION_MODEL, {})
        if not production:
            continue
        dates = [r["event_date"] for r in inside]
        windows.append(BacktestWindow(
            title, date.fromisoformat(min(dates)), date.fromisoformat(max(dates)),
            [r for r in everything if r], [r for r in priced if r],
            metrics.calibration_bins([v[1] for v in production.values()],
                                     [v[0] for v in production.values()], n_bins=5)))
    return windows
