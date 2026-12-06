"""Compute the display ratings and write them to the derived rating tables.

``rebuild`` replays every completed bout through the Glicko-style system and
replaces ``fighter_rating_history`` and ``fighter_current_rating`` in one
transaction, so readers never see a half-built table. It is a pure function
of the fights in the database and the ``as_of`` date.
"""

from __future__ import annotations

import sqlite3
from datetime import date

from agentpredict.modeling.dataset import load_bouts
from agentpredict.modeling.features import FeatureConfig
from agentpredict.ratings.elo import Bout
from agentpredict.ratings.glicko import GlickoConfig, GlickoSystem

__all__ = ["ACTIVE_WINDOW_DAYS", "rebuild"]

ACTIVE_WINDOW_DAYS = 730  # "active" = fought within the last 24 months


def rebuild(conn: sqlite3.Connection, *, as_of: date | None = None,
            config: GlickoConfig | None = None) -> dict[str, int]:
    """Recompute both rating tables; returns the row counts written.

    ``as_of`` (default: today) is the date "current" refers to: it sets how far
    each fighter's uncertainty has widened since their last bout and who
    counts as active. Bouts dated after it are ignored.
    """
    as_of = as_of or date.today()
    system = GlickoSystem(config or FeatureConfig().glicko)
    bouts = [b for b in load_bouts(conn) if b.day <= as_of]

    history, latest = [], {}
    counts: dict[int, int] = {}
    for bout in bouts:
        rated = system.update(Bout(bout.fight_id, bout.day, bout.fighter_a, bout.fighter_b,
                                   bout.outcome, bout.method))
        history.append((bout.fight_id, bout.fighter_a, rated.pre_a, rated.post_a,
                        rated.rd_pre_a, rated.rd_post_a))
        history.append((bout.fight_id, bout.fighter_b, rated.pre_b, rated.post_b,
                        rated.rd_pre_b, rated.rd_post_b))
        for fighter in (bout.fighter_a, bout.fighter_b):
            counts[fighter] = counts.get(fighter, 0) + 1
            latest[fighter] = bout

    current = [
        (fighter, system.rating(fighter), system.deviation(fighter, as_of), counts[fighter],
         bout.day.isoformat(), bout.weight_class,
         int((as_of - bout.day).days <= ACTIVE_WINDOW_DAYS))
        for fighter, bout in sorted(latest.items())
    ]
    with conn:
        conn.execute("DELETE FROM fighter_rating_history")
        conn.execute("DELETE FROM fighter_current_rating")
        conn.executemany(
            "INSERT INTO fighter_rating_history "
            "(fight_id, fighter_id, rating_pre, rating_post, rd_pre, rd_post) "
            "VALUES (?, ?, ?, ?, ?, ?)", history)
        conn.executemany(
            "INSERT INTO fighter_current_rating "
            "(fighter_id, rating, rd, bouts, last_fight_date, weight_class, is_active) "
            "VALUES (?, ?, ?, ?, ?, ?, ?)", current)
    return {"fighter_rating_history": len(history), "fighter_current_rating": len(current)}
