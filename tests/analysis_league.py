"""A tiny league for the analysis tests: one coming card with a forecast and a market.

Ada Stone (two wins) meets Bea Rivers (a win and a loss) in the main event of
UFC 900; Cy Moss meets Dee Park below them. Bout 10 has a model forecast in
the ledger, a firm Polymarket quote and a flat price series; bout 11 has only
a forecast; bout 12, between two debutants, has nothing. Bout 13 has a
forecast but is on a later card.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

from agentpredict import db, ledger

NOW = datetime(2026, 12, 6, 18, 0, tzinfo=UTC)
EVENT_DAY = "2026-12-12"
MODEL = "model/logistic-v1"
FACTORS = {"Ratings": 0.42, "Age": -0.2, "Striking": 0.01}


def stamp(moment: datetime) -> str:
    return moment.strftime("%Y-%m-%dT%H:%M:%SZ")


def make(path, now: datetime = NOW):
    """The league as it stands at ``now``, six days before UFC 900."""
    day = now.date()

    def born(age: int) -> str:                  # that age on fight night, whatever today is
        return (day - timedelta(days=round(age * 365.25) + 150)).isoformat()

    conn = db.connect(path)
    db.migrate(conn)
    conn.executemany(
        "INSERT INTO fighters (fighter_id, slug, name, date_of_birth, height_in, reach_in, stance) "
        "VALUES (?, ?, ?, ?, ?, ?, ?)",
        [(1, "ada-stone", "Ada Stone", born(36), 66.0, 68.0, "Orthodox"),
         (2, "bea-rivers", "Bea Rivers", born(30), 65.0, 70.5, "Southpaw"),
         (3, "cy-moss", "Cy Moss", None, None, None, None),
         (4, "dee-park", "Dee Park", born(32), 64.0, 64.0, None),
         (5, "eve-lund", "Eve Lund", None, None, None, None),
         (6, "fay-cole", "Fay Cole", None, None, None, None)])
    conn.executemany(
        "INSERT INTO events (event_id, slug, name, event_date, status) VALUES (?, ?, ?, ?, ?)",
        [(1, "ufc-800", "UFC 800", (day - timedelta(days=218)).isoformat(), "completed"),
         (2, "ufc-801", "UFC 801", (day - timedelta(days=127)).isoformat(), "completed"),
         (3, "ufc-900", "UFC 900: Stone vs. Rivers", (day + timedelta(days=6)).isoformat(),
          "scheduled"),
         (4, "ufc-901", "UFC 901", (day + timedelta(days=41)).isoformat(), "scheduled")])
    conn.executemany(
        """INSERT INTO fights (fight_id, event_id, card_position, fighter_a_id, fighter_b_id,
                               weight_class, gender, scheduled_rounds, status, outcome, method,
                               end_round, end_time_s, duration_s)
           VALUES (?, ?, ?, ?, ?, 'Women''s Flyweight', 'F', 3, 'completed', ?, ?, ?, 100, ?)""",
        [(1, 1, 1, 1, 3, "a", "KO/TKO", 2, 400),         # Ada stopped Cy
         (2, 1, 2, 4, 2, "a", "U-DEC", 3, 900),          # Dee outpointed Bea
         (3, 2, 1, 4, 1, "b", "SUB", 1, 200),            # Ada submitted Dee
         (4, 2, 2, 2, 3, "a", "S-DEC", 3, 900)])         # Bea edged Cy
    conn.executemany(
        """INSERT INTO fights (fight_id, event_id, card_position, fighter_a_id, fighter_b_id,
                               weight_class, gender, is_title_fight, scheduled_rounds, status)
           VALUES (?, ?, ?, ?, ?, 'Women''s Flyweight', 'F', ?, ?, 'scheduled')""",
        [(10, 3, 1, 1, 2, 1, 5), (11, 3, 2, 3, 4, 0, 3), (12, 3, 3, 5, 6, 0, 3),
         (13, 4, 1, 3, 5, 0, 3)])
    stats = []                                           # (fight, fighter, sig landed, attempted, td, td attempts)
    for fight_id, fighter_id, landed, attempted, td, td_attempts in (
            (1, 1, 40, 80, 1, 2), (1, 3, 20, 60, 0, 1), (3, 1, 10, 20, 1, 1), (3, 4, 5, 20, 0, 0),
            (2, 2, 60, 150, 0, 3), (2, 4, 75, 150, 2, 4), (4, 2, 45, 100, 1, 2), (4, 3, 30, 90, 0, 0)):
        stats.append((fight_id, fighter_id, 1, 0, landed, attempted, landed, attempted, td,
                      td_attempts, 0, 0, 30, *[0] * 12))
    conn.executemany(f"INSERT INTO fight_round_stats VALUES ({', '.join('?' * 25)})", stats)
    conn.execute(
        """INSERT INTO markets (market_id, venue, venue_market_id, venue_slug, title, outcome0,
                                outcome1, token0, fight_id, outcome0_is_a, first_seen_at, last_seen_at)
           VALUES (1, 'polymarket', 'c1', 'slug-1', 't', 'Ada Stone', 'Bea Rivers', 'tok', 10, 1,
                   ?, ?)""", (stamp(now - timedelta(days=5)), stamp(now - timedelta(hours=1))))
    conn.commit()
    issued = now - timedelta(hours=11)
    forecast(conn, 10, 0.62, when=issued)
    forecast(conn, 11, 0.5, when=issued, factors={})
    forecast(conn, 13, 0.7, when=issued)
    quote(conn, 0.55, when=now - timedelta(minutes=20))
    prices(conn, [(48, 0.55), (0.2, 0.55)], now=now)
    return conn


def forecast(conn, fight_id: int, prob_a: float, *, when: datetime = NOW,
             factors: dict | None = None) -> None:
    ledger.append(conn, fight_id=fight_id, forecaster=MODEL, prob_a=prob_a, issued_at=when,
                  detail={"factors": FACTORS if factors is None else factors})
    conn.commit()


def quote(conn, mid: float, *, when: datetime = NOW, spread: float = 0.02,
          volume: float = 25000.0) -> None:
    """A Polymarket snapshot for bout 10 with the given midpoint for Ada."""
    conn.execute(
        "INSERT INTO market_snapshots (market_id, observed_at, best_bid, best_ask, volume) "
        "VALUES (1, ?, ?, ?, ?)", (stamp(when), mid - spread / 2, mid + spread / 2, volume))
    conn.commit()


def prices(conn, points: list[tuple[float, float]], *, now: datetime = NOW) -> None:
    """Price points for bout 10: (hours before ``now``, Ada's price)."""
    conn.executemany(
        "INSERT OR REPLACE INTO market_price_history (market_id, t, price0) VALUES (1, ?, ?)",
        [(int((now - timedelta(hours=hours)).timestamp()), price) for hours, price in points])
    conn.commit()
