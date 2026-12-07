"""Builders for documents shaped like fight-canon-db's JSON files. All names are invented."""

from __future__ import annotations

import json

FIGHT_COLS = ["fight_id", "card", "division", "has_stats", "a_id", "a_name", "a_res", "b_id",
              "b_name", "b_res", "weight_class", "title_fight", "scheduled_rounds", "method",
              "end_round", "end_time", "time_format", "referee", "details", "overturned",
              "no_contest"]
STAT_COLS = ["fighter_id", "round", "knockdowns", "sig_str_land", "sig_str_att", "total_str_land",
             "total_str_att", "td_land", "td_att", "sub_att", "reversals", "ctrl_sec", "head_land",
             "head_att", "body_land", "body_att", "leg_land", "leg_att", "dist_land", "dist_att",
             "clinch_land", "clinch_att", "ground_land", "ground_att", "source"]


def stat_row(fighter_id: int, rnd: int, *, sig: int = 10, crew: str = "ufcstats") -> list:
    return [fighter_id, rnd, 0, sig, sig + 12, sig + 4, sig + 18, 1, 3, 0, 0, 45, sig - 4, sig,
            2, 5, 2, 7, sig - 3, sig + 6, 2, 4, 1, 2, crew]


def fight(fight_id, a, b, *, result=("W", "L"), method="Decision - Unanimous", end_round=3,
          end_time="5:00", label="Lightweight Bout", referee="Rhea Okafor", stat_rounds=None,
          crew="ufcstats"):
    """One bout: ``a`` and ``b`` are ``(source id, name)``. Returns (fight row, stats entry)."""
    row = [fight_id, fight_id, label.replace(" Bout", ""), 1, a[0], a[1], result[0], b[0], b[1],
           result[1], label, 0, 3, method, end_round, end_time, "3 Rnd (5-5-5)", referee,
           None, 0, 0]
    rounds = end_round if stat_rounds is None else stat_rounds
    rows = [stat_row(who[0], r, sig=10 + r + i, crew=crew)
            for r in range(1, rounds + 1) for i, who in enumerate((a, b))]
    entry = [{"source": crew, "cage": False, "cols": STAT_COLS, "rows": rows}] if rows else []
    return row, entry


def event(event_id, name, on, fights, *, promotion="UFC") -> str:
    return json.dumps({
        "event": {"event_id": event_id, "name": name, "date": on, "location": "Lisbon, Portugal",
                  "promotion": promotion, "coverage": "full", "card_complete": 1},
        "aliases": {}, "ufcstats": {},
        "fights": {"cols": FIGHT_COLS, "rows": [row for row, _ in fights]},
        "stats": {str(row[0]): entry for row, entry in fights if entry},
        "scores": {"cols": [], "fights": {}}, "odds": {"cols": [], "fights": {}},
    })


def event_list(*events) -> str:
    """``events``: (event id, name, ISO date, bout count), newest first."""
    return json.dumps({"cols": ["event_id", "name", "date", "location", "promotion", "n"],
                       "rows": [[i, name, on, "Lisbon, Portugal", "UFC", n]
                                for i, name, on, n in events]})


def fighter(fighter_id, name, *, dob="1994-03-02", height=70, reach=72.5, stance="Southpaw",
            ufcstats=None, fought=()) -> str:
    """``fought``: ISO dates of bouts anywhere, newest first."""
    return json.dumps({
        "fighter": {"fighter_id": fighter_id, "name": name, "nickname": None, "dob": dob,
                    "height_in": height, "reach_in": reach, "weight_lbs": 155, "stance": stance,
                    "nationality": None, "wins": 9, "losses": 2, "draws": 0, "no_contests": 0},
        "aliases": {"ufcstats": [ufcstats]} if ufcstats else {},
        "fights": {"cols": ["date", "event", "promotion", "result", "opp"],
                   "rows": [[on, "Harbour Fights 12", "Harbour Fights", "W", "Somebody Else"]
                            for on in fought]},
        "stats": {"cols": [], "rows": []},
    })


def search(*hits, split=False) -> str:
    """One name-search file. ``hits``: (fighter id, name, every word they are known by)."""
    return json.dumps({"split": split,
                       "cols": ["fighter_id", "name", "nickname", "wins", "losses", "draws",
                                "no_contests", "n", "w", "l", "d", "nc", "words"],
                       "rows": [[i, name, None, 8, 1, 0, 0, 9, 8, 1, 0, 0, words]
                                for i, name, words in hits]})


def meta(*split_prefixes) -> str:
    return json.dumps({"stats": {}, "splits": {"sf": list(split_prefixes), "se": []}})
