#!/usr/bin/env python3
"""Deterministic (no-LLM) baseline for the W1 scouting report.

Rule-based sentence selection from the same profile JSON the models receive.
It cannot hallucinate a number, costs nothing, and runs in microseconds; the
price is flatter prose. Used as the fallback tier in the routing policy and as
the reference point for "is the LLM adding anything?".

Usage:  python3 template_baseline.py            # prints all three fixtures
"""
from __future__ import annotations

import json
import pathlib

HERE = pathlib.Path(__file__).parent


def scouting_report(f: dict) -> str:
    r, w, s, g = f["record"], f["win_methods"], f["striking"], f["grappling"]
    last = f["name"].split()[-1]
    rec = f"{r['wins']}-{r['losses']}" + (f"-{r['draws']}" if r["draws"] else "")
    top = max(w, key=w.get)
    method_name = {"ko_tko": "knockout", "submission": "submission", "decision": "decision"}[top]
    p1 = [f"{f['name']} is a {f['age']}-year-old {f['stance'].lower()} competing at "
          f"{f['division'].lower()} with a {rec} record.",
          f"The most common route to victory is {method_name} ({w[top]} of {r['wins']} wins), "
          f"and {f['finish_rate_pct']}% of the wins have come inside the distance."]
    if f["streak"]["count"] >= 2:
        p1.append(f"{last} enters on a {f['streak']['count']}-fight {f['streak']['type']} streak.")

    # style paragraph: choose the branch from the data, not from the name
    p2 = []
    diff = round(s["sig_strikes_landed_per_min"] - s["sig_strikes_absorbed_per_min"], 2)
    p2.append(f"On the feet {last} lands {s['sig_strikes_landed_per_min']} significant strikes "
              f"per minute at {s['sig_strike_accuracy_pct']}% accuracy while absorbing "
              f"{s['sig_strikes_absorbed_per_min']}, a differential of {diff:+}.")
    if g["takedowns_per_15min"] >= 2.0 or g["control_time_pct"] >= 25:
        p2.append(f"The grappling is the centre of the game: {g['takedowns_per_15min']} takedowns "
                  f"per 15 minutes at {g['takedown_accuracy_pct']}% accuracy and control for "
                  f"{g['control_time_pct']}% of fight time.")
    elif s["position_split_pct"]["distance"] >= 75:
        p2.append(f"{s['position_split_pct']['distance']}% of that output comes at distance, and "
                  f"with {g['takedowns_per_15min']} takedowns per 15 minutes the wrestling is "
                  f"rarely used offensively.")
    if s["knockdowns_per_15min"] >= 1.0:
        p2.append(f"Power is a defining trait at {s['knockdowns_per_15min']} knockdowns per 15 minutes.")
    if s["target_split_pct"]["leg"] >= 25:
        p2.append(f"Leg attacks make up {s['target_split_pct']['leg']}% of significant strikes.")

    # vulnerability paragraph
    p3 = []
    if s["sig_strike_defense_pct"] < 55:
        p3.append(f"The clearest weakness is defensive: {last} avoids only "
                  f"{s['sig_strike_defense_pct']}% of significant strikes.")
    if g["takedown_defense_pct"] < 80:
        p3.append(f"Takedown defense of {g['takedown_defense_pct']}% leaves room for wrestlers.")
    if not p3:
        p3.append(f"Defensively the numbers are strong: {s['sig_strike_defense_pct']}% significant "
                  f"strike defense and {g['takedown_defense_pct']}% takedown defense.")
    losses = [b for b in f["last5"] if b["result"] == "L"]
    if losses:
        b = losses[0]
        p3.append(f"The most recent loss in the last five came against {b['opponent']} by "
                  f"{b['method'].lower()}.")
    if f["model"]["days_since_last_fight"] > 365:
        p3.append(f"It has been {f['model']['days_since_last_fight']} days since the last fight, "
                  f"so ring rust is a consideration.")
    return "\n\n".join(" ".join(p) for p in (p1, p2, p3))


if __name__ == "__main__":
    fx = json.loads((HERE / "fixtures/fighters.json").read_text())
    by_id = {f["fighter_id"]: f for f in fx["fighters"]}
    for fid in fx["scouting_report_ids"]:
        text = scouting_report(by_id[fid])
        print(f"--- {fid} ({len(text.split())} words) ---\n{text}\n")
