#!/usr/bin/env python3
"""Local-inference benchmark harness for AgentPredictMMA (standard library only).

Runs four workloads against one Ollama model, sequentially, and writes
results/<model>.json with every output plus per-request timings.

  W1  fighter scouting report   (150-250 words from one profile JSON)
  W2  matchup preview           (200-400 words from two profiles + model probs)
  W3  news -> strict JSON       (Ollama structured outputs with a JSON schema)
  W4  Q&A with tool calling     (run_sql / get_prediction over in-memory SQLite)

Usage:
    python3 bench.py MODEL [--workloads w1,w2,w3,w4] [--seeds 11,23]
                           [--num-gpu N] [--tag NAME] [--keep-loaded]

All fixtures are synthetic (see fixtures/*.json). Nothing here reads the
product database or any secret.
"""
from __future__ import annotations

import argparse
import contextlib
import datetime
import json
import pathlib
import re
import sqlite3
import time

import ollama_client as oc

HERE = pathlib.Path(__file__).parent
NUM_CTX = 4096  # matches the server's OLLAMA_CONTEXT_LENGTH


def read(rel: str) -> str:
    return (HERE / rel).read_text().strip()


def slug(model: str) -> str:
    return re.sub(r"[^A-Za-z0-9._-]+", "_", model)


# --------------------------------------------------------------------------
# Fixtures
# --------------------------------------------------------------------------

def load_fixtures() -> dict:
    fx = json.loads(read("fixtures/fighters.json"))
    by_id = {f["fighter_id"]: f for f in fx["fighters"]}
    matchups = []
    for m in fx["matchups"]:
        full = {k: v for k, v in m.items() if k not in ("fighter_a", "fighter_b")}
        full["fighter_a"] = by_id[m["fighter_a"]]
        full["fighter_b"] = by_id[m["fighter_b"]]
        # keep prediction last so it is closest to the instruction
        full["prediction"] = full.pop("prediction")
        matchups.append(full)
    return {
        "fighters": fx["fighters"],
        "scouting": [by_id[i] for i in fx["scouting_report_ids"]],
        "matchups": matchups,
        "raw_matchups": fx["matchups"],
        "news": json.loads(read("fixtures/news_items.json"))["items"],
        "qa": json.loads(read("fixtures/qa_cases.json"))["cases"],
    }


# --------------------------------------------------------------------------
# Prose checks (W1/W2): length, formatting, number grounding
# --------------------------------------------------------------------------

NUM_RE = re.compile(r"\d+(?:\.\d+)?")


def _leaves(obj, path=()):
    if isinstance(obj, dict):
        for k, v in obj.items():
            yield from _leaves(v, path + (k,))
    elif isinstance(obj, list):
        for i, v in enumerate(obj):
            yield from _leaves(v, path + (i,))
    else:
        yield path, obj


def allowed_numbers(source: dict) -> dict:
    """Numbers a faithful writer may state, mapped to why they are allowed."""
    allowed: dict[float, str] = {}

    def add(x: float, why: str):
        allowed.setdefault(round(float(x), 4), why)

    for path, v in _leaves(source):
        for key in path:                       # e.g. the 15 in "takedowns_per_15min"
            if isinstance(key, str):
                for tok in NUM_RE.findall(key):
                    add(float(tok), "in_json_key")
        if isinstance(v, bool) or v is None:
            continue
        if isinstance(v, (int, float)):
            add(v, "in_json")
            if isinstance(v, float) and 0 <= v <= 1:      # probability -> percent
                add(round(v * 100, 2), "prob_as_percent")
                add(round(100 - v * 100, 2), "prob_complement")
        elif isinstance(v, str):
            for tok in NUM_RE.findall(v):
                add(float(tok), "in_json_string")
    # same-stat differences between the two fighters of a matchup
    if "fighter_a" in source and "fighter_b" in source:
        la = dict(_leaves(source["fighter_a"]))
        lb = dict(_leaves(source["fighter_b"]))
        for p, va in la.items():
            vb = lb.get(p)
            if all(isinstance(x, (int, float)) and not isinstance(x, bool)
                   for x in (va, vb)):
                add(round(abs(va - vb), 2), "a_b_difference")
        pred = source.get("prediction", {})
        if "p_a_win" in pred and "market_implied_p_a" in pred:
            d = abs(pred["p_a_win"] - pred["market_implied_p_a"])
            add(round(d, 2), "model_market_gap")
            add(round(d * 100, 2), "model_market_gap")
            add(round((1 - pred["market_implied_p_a"]) * 100, 2), "prob_complement")
    return allowed


def prose_metrics(text: str, source: dict, lo: int, hi: int) -> dict:
    words = len(re.findall(r"\b[\w'’%.-]+\b", text))
    allowed = allowed_numbers(source)
    flagged, derived, seen = [], [], 0
    for tok in NUM_RE.findall(text):
        seen += 1
        why = allowed.get(round(float(tok), 4))
        if why is None:
            flagged.append(tok)
        elif why not in ("in_json", "in_json_string", "in_json_key", "prob_as_percent"):
            derived.append(f"{tok}:{why}")
    return {
        "words": words,
        "length_ok": lo <= words <= hi,
        "markdown": bool(re.search(r"(^|\n)\s*(#{1,6} |[-*] |\d+\. )|\*\*", text)),
        "numbers_stated": seen,
        "numbers_ungrounded": flagged,   # candidates for hallucination; review by hand
        "numbers_derived": derived,
    }


# --------------------------------------------------------------------------
# W3: structured extraction
# --------------------------------------------------------------------------

NULLABLE_STR = {"type": ["string", "null"]}
W3_SCHEMA = {
    "type": "object",
    "properties": {
        "fighter_name": NULLABLE_STR,
        "event_type": {"type": "string",
                       "enum": ["injury", "weight_miss", "camp_change", "suspension", "none"]},
        "body_part": NULLABLE_STR,
        "severity": {"type": "string", "enum": ["minor", "moderate", "severe", "unknown"]},
        "bout_status": {"type": "string", "enum": ["on", "off", "changed", "unknown"]},
        "weight_missed_by_lbs": {"type": ["number", "null"]},
        "old_camp": NULLABLE_STR,
        "new_camp": NULLABLE_STR,
        "replacement_opponent": NULLABLE_STR,
        "source_confidence": {"type": "string", "enum": ["confirmed", "reported", "rumor"]},
    },
    "required": ["fighter_name", "event_type", "body_part", "severity", "bout_status",
                 "weight_missed_by_lbs", "old_camp", "new_camp", "replacement_opponent",
                 "source_confidence"],
    "additionalProperties": False,
}
# Fields a wrong value would corrupt a prediction feature; scored strictly.
W3_CRITICAL = ["event_type", "fighter_name", "bout_status", "weight_missed_by_lbs",
               "new_camp", "replacement_opponent"]
W3_SOFT = ["body_part", "severity", "old_camp", "source_confidence"]


def schema_errors(obj) -> list:
    """Tiny validator for W3_SCHEMA (avoids a jsonschema dependency)."""
    if not isinstance(obj, dict):
        return ["not an object"]
    errs = []
    props = W3_SCHEMA["properties"]
    for k in W3_SCHEMA["required"]:
        if k not in obj:
            errs.append(f"missing {k}")
    for k, v in obj.items():
        if k not in props:
            errs.append(f"extra {k}")
            continue
        spec = props[k]
        types = spec["type"] if isinstance(spec["type"], list) else [spec["type"]]
        ok = ((v is None and "null" in types)
              or (isinstance(v, str) and "string" in types)
              or (isinstance(v, (int, float)) and not isinstance(v, bool) and "number" in types))
        if not ok:
            errs.append(f"type {k}")
        elif "enum" in spec and v not in spec["enum"]:
            errs.append(f"enum {k}")
    return errs


def _norm(s):
    return re.sub(r"[^a-z0-9 ]", "", s.lower()).strip() if isinstance(s, str) else s


def field_correct(field: str, pred, gold, gold_event: str) -> bool:
    if field == "weight_missed_by_lbs":
        if gold is None or pred is None:
            return gold is None and pred is None
        return abs(float(pred) - float(gold)) <= 0.051
    if field == "fighter_name" and gold_event == "none":
        return True  # who "the fighter" is in a no-event paragraph is not meaningful
    if field == "source_confidence":       # soft: confirmed vs not confirmed
        return (pred == "confirmed") == (gold == "confirmed")
    if gold is None:
        return pred is None or _norm(pred) in ("", "none", "null", "na", "unknown")
    if pred is None:
        return False
    if field in ("event_type", "bout_status", "severity"):
        return pred == gold
    p, g = _norm(pred), _norm(gold)
    return g in p or p in g and len(p) >= 3


def score_extraction(raw: str, gold: dict) -> dict:
    out = {"json_valid": False, "schema_valid": False}
    try:
        obj = json.loads(raw)
        out["json_valid"] = True
    except Exception as e:
        out["error"] = f"parse: {e}"
        return out
    errs = schema_errors(obj)
    out["schema_valid"] = not errs
    if errs:
        out["schema_errors"] = errs
    if isinstance(obj, dict):
        wrong = [f for f in W3_CRITICAL + W3_SOFT
                 if not field_correct(f, obj.get(f), gold.get(f), gold["event_type"])]
        out["wrong_fields"] = wrong
        out["critical_correct"] = sum(f not in wrong for f in W3_CRITICAL)
        out["critical_total"] = len(W3_CRITICAL)
        out["all_critical_correct"] = not any(f in wrong for f in W3_CRITICAL)
        out["soft_correct"] = sum(f not in wrong for f in W3_SOFT)
        out["soft_total"] = len(W3_SOFT)
    return out


# --------------------------------------------------------------------------
# W4: tool calling over SQLite
# --------------------------------------------------------------------------

W4_TOOLS = [
    {"type": "function", "function": {
        "name": "run_sql",
        "description": "Run one read-only SQLite SELECT statement against the MMA database and return up to 20 rows.",
        "parameters": {"type": "object",
                       "properties": {"query": {"type": "string", "description": "A single SELECT statement."}},
                       "required": ["query"]}}},
    {"type": "function", "function": {
        "name": "get_prediction",
        "description": "Get our model's win probabilities and method probabilities for an upcoming bout between two fighters.",
        "parameters": {"type": "object",
                       "properties": {"fighter_a": {"type": "string", "description": "Name of one fighter."},
                                      "fighter_b": {"type": "string", "description": "Name of the other fighter."}},
                       "required": ["fighter_a", "fighter_b"]}}},
]


def build_db(fx: dict) -> sqlite3.Connection:
    db = sqlite3.connect(":memory:")
    db.execute("""CREATE TABLE fighters(name, division, age, height_cm, reach_cm, stance, team,
        wins, losses, draws, ko_wins, sub_wins, dec_wins,
        sig_strikes_landed_per_min, sig_strike_accuracy_pct, sig_strikes_absorbed_per_min,
        sig_strike_defense_pct, takedowns_per_15min, takedown_accuracy_pct, takedown_defense_pct,
        control_time_pct, elo)""")
    db.execute("CREATE TABLE fights(fighter, opponent, date, result, method, round, time)")
    db.execute("CREATE TABLE upcoming_bouts(event, weight_class, fighter_a, fighter_b, scheduled_rounds, title_fight)")
    names = {}
    for f in fx["fighters"]:
        names[f["fighter_id"]] = f["name"]
        s, g, r, w = f["striking"], f["grappling"], f["record"], f["win_methods"]
        db.execute("INSERT INTO fighters VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)", (
            f["name"], f["division"], f["age"], f["height_cm"], f["reach_cm"], f["stance"], f["team"],
            r["wins"], r["losses"], r["draws"], w["ko_tko"], w["submission"], w["decision"],
            s["sig_strikes_landed_per_min"], s["sig_strike_accuracy_pct"],
            s["sig_strikes_absorbed_per_min"], s["sig_strike_defense_pct"],
            g["takedowns_per_15min"], g["takedown_accuracy_pct"], g["takedown_defense_pct"],
            g["control_time_pct"], f["model"]["elo"]))
        for b in f["last5"]:
            db.execute("INSERT INTO fights VALUES (?,?,?,?,?,?,?)", (
                f["name"], b["opponent"], b["date"], b["result"], b["method"], b["round"], b["time"]))
    for m in fx["raw_matchups"]:
        db.execute("INSERT INTO upcoming_bouts VALUES (?,?,?,?,?,?)", (
            m["event"], m["weight_class"], names[m["fighter_a"]], names[m["fighter_b"]],
            m["scheduled_rounds"], int(m["title_fight"])))
    db.commit()

    def authorizer(action, *_):
        ok = (sqlite3.SQLITE_SELECT, sqlite3.SQLITE_READ, sqlite3.SQLITE_FUNCTION)
        return sqlite3.SQLITE_OK if action in ok else sqlite3.SQLITE_DENY
    db.set_authorizer(authorizer)
    return db


def exec_tool(name: str, args, db: sqlite3.Connection, fx: dict) -> tuple[str, bool]:
    """Returns (tool result text, well_formed_and_succeeded)."""
    if not isinstance(args, dict):
        return json.dumps({"error": "arguments must be an object"}), False
    if name == "run_sql":
        q = args.get("query")
        if not isinstance(q, str):
            return json.dumps({"error": "missing 'query'"}), False
        try:
            cur = db.execute(q)
            cols = [c[0] for c in cur.description or []]
            rows = [dict(zip(cols, r, strict=True)) for r in cur.fetchmany(20)]
            return json.dumps({"rows": rows, "row_count": len(rows)}), True
        except Exception as e:
            return json.dumps({"error": str(e)}), False
    if name == "get_prediction":
        a, b = args.get("fighter_a"), args.get("fighter_b")
        if not (isinstance(a, str) and isinstance(b, str)):
            return json.dumps({"error": "missing fighter_a/fighter_b"}), False
        names = {f["fighter_id"]: f["name"] for f in fx["fighters"]}

        def match(q, full):
            q, full = q.lower().strip(), full.lower()
            return bool(q) and (q in full or full.split()[-1] in q)
        for m in fx["raw_matchups"]:
            na, nb = names[m["fighter_a"]], names[m["fighter_b"]]
            if (match(a, na) and match(b, nb)) or (match(a, nb) and match(b, na)):
                return json.dumps({"fighter_a": na, "fighter_b": nb, **m["prediction"]}), True
        return json.dumps({"error": "no upcoming bout found for these fighters"}), True
    return json.dumps({"error": f"unknown tool {name}"}), False


def _contains(answer: str, needle: str) -> bool:
    if re.fullmatch(r"\d+(\.\d+)?", needle):
        return re.search(rf"(?<![\d.]){re.escape(needle)}(?!\d|\.\d)", answer) is not None
    return needle.lower() in answer.lower()


def grade_answer(answer: str, case: dict) -> list:
    problems = []
    for need in case.get("answer_must_contain", []):
        alts = need if isinstance(need, list) else [need]
        if not any(_contains(answer, a) for a in alts):
            problems.append(f"missing {alts}")
    anyof = case.get("answer_must_contain_any")
    if anyof and not any(_contains(answer, a) for a in anyof):
        problems.append("missing not-in-database statement")
    for bad in case.get("answer_must_not_contain", []):
        if _contains(answer, bad):
            problems.append(f"forbidden {bad}")
    return problems


def run_qa_case(model: str, case: dict, db, fx: dict, opts: dict) -> dict:
    messages = [{"role": "system", "content": read("prompts/w4_assistant_system.txt")},
                {"role": "user", "content": case["question"]}]
    calls, rounds, agg = [], 0, {"prompt_tokens": 0, "output_tokens": 0, "eval_s": 0.0,
                                  "prompt_eval_s": 0.0}
    t0 = time.monotonic()
    answer, first_turn_s = "", None
    for _ in range(5):
        resp = oc.chat(model, messages, options=opts, tools=W4_TOOLS)
        rounds += 1
        if first_turn_s is None:
            first_turn_s = resp["_wall_s"]
        t = oc.timings(resp)
        for k in agg:
            agg[k] += t[k] or 0
        msg = resp.get("message", {})
        tcs = msg.get("tool_calls") or []
        if not tcs:
            answer = msg.get("content", "")
            break
        messages.append({"role": "assistant", "content": msg.get("content", ""),
                         "tool_calls": tcs})
        for tc in tcs:
            fn = tc.get("function", {})
            name, args = fn.get("name"), fn.get("arguments")
            if isinstance(args, str):
                with contextlib.suppress(Exception):
                    args = json.loads(args)
            result, ok = exec_tool(name, args, db, fx)
            calls.append({"name": name, "arguments": args, "ok": ok, "result": result[:600]})
            messages.append({"role": "tool", "tool_name": name, "content": result})
    wall = round(time.monotonic() - t0, 2)
    used = [c["name"] for c in calls]
    problems = grade_answer(answer, case)
    exp = case.get("expect_tool")
    if exp and exp not in used:
        problems.append(f"expected tool {exp} not called")
    if exp is None and used:
        problems.append("unnecessary tool call")
    if not answer.strip():
        problems.append("no final answer")
    if calls and not calls[-1]["ok"]:
        problems.append("last tool call failed")
    return {"workload": "w4", "item": case["id"], "question": case["question"],
            "answer": answer, "tool_calls": calls, "rounds": rounds,
            "malformed_calls": sum(not c["ok"] for c in calls),
            "passed": not problems, "problems": problems,
            "wall_s": wall, "first_turn_s": first_turn_s,
            "gen_tps": round(agg["output_tokens"] / agg["eval_s"], 2) if agg["eval_s"] else None,
            **{k: round(v, 3) if isinstance(v, float) else v for k, v in agg.items()}}


# --------------------------------------------------------------------------
# Runner
# --------------------------------------------------------------------------

def gen_prose(model, system, user, opts, think=False) -> tuple[dict, dict]:
    with oc.Sampler() as s:
        resp = oc.chat(model, [{"role": "system", "content": system},
                               {"role": "user", "content": user}], options=opts, think=think)
    row = oc.timings(resp)
    if think:
        row["thinking_chars"] = len(resp.get("message", {}).get("thinking") or "")
    row["wall_s"] = resp["_wall_s"]
    row.update(s.summary())
    return resp, row


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("model")
    ap.add_argument("--workloads", default="w1,w2,w3,w4")
    ap.add_argument("--seeds", default="11,23", help="seeds for W1/W2 (one output per seed)")
    ap.add_argument("--num-gpu", type=int, default=None, help="override layer offload (0 = CPU only)")
    ap.add_argument("--num-thread", type=int, default=None)
    ap.add_argument("--opt", action="append", default=[], metavar="KEY=VALUE",
                    help="extra Ollama option for every request, e.g. presence_penalty=0")
    ap.add_argument("--think", action="store_true", help="enable thinking for W1/W2 (default off)")
    ap.add_argument("--prompt-variant", default=None,
                    help="use prompts/<name>.<variant>.txt for the W1/W2 system prompt, e.g. v2")
    ap.add_argument("--tag", default=None, help="suffix for the results file, e.g. 'cpu'")
    ap.add_argument("--keep-loaded", action="store_true")
    args = ap.parse_args()

    fx = load_fixtures()
    workloads = args.workloads.split(",")
    seeds = [int(s) for s in args.seeds.split(",")]
    base = {"num_ctx": NUM_CTX}
    if args.num_gpu is not None:
        base["num_gpu"] = args.num_gpu
    if args.num_thread is not None:
        base["num_thread"] = args.num_thread
    for kv in args.opt:
        k, v = kv.split("=", 1)
        base[k] = json.loads(v)

    name = slug(args.model) + (f"__{args.tag}" if args.tag else "")
    out_path = HERE / "results" / f"{name}.json"
    result = {"model": args.model, "tag": args.tag, "options": base, "think": args.think,
              "started": datetime.datetime.now().isoformat(timespec="seconds"),
              "model_info": oc.show(args.model), "rows": []}

    def save():
        out_path.write_text(json.dumps(result, indent=1))

    def log(row):
        result["rows"].append(row)
        brief = {k: row.get(k) for k in ("workload", "item", "seed", "wall_s", "gen_tps",
                                         "words", "length_ok", "numbers_ungrounded",
                                         "schema_valid", "all_critical_correct", "wrong_fields",
                                         "passed", "problems") if row.get(k) is not None}
        print(json.dumps(brief), flush=True)
        save()

    # Warm-up: load the model and record load time + placement.
    oc.unload(args.model)
    time.sleep(2)
    with oc.Sampler() as s:
        resp = oc.chat(args.model, [{"role": "user", "content": "Reply with the single word: ready"}],
                       options={**base, "num_predict": 8, "temperature": 0})
    result["load"] = {**oc.timings(resp), **oc.ps_entry(args.model), **s.summary()}
    print("load:", json.dumps(result["load"]), flush=True)
    save()

    pv = f".{args.prompt_variant}" if args.prompt_variant else ""
    result["prompt_variant"] = args.prompt_variant

    if "w1" in workloads:
        system, user_t = read(f"prompts/w1_scouting_system{pv}.txt"), read("prompts/w1_scouting_user.txt")
        for f in fx["scouting"]:
            for seed in seeds:
                opts = {**base, "temperature": 0.4, "seed": seed,
                        "num_predict": 2500 if args.think else 600}
                resp, row = gen_prose(args.model, system,
                                      user_t.replace("{profile_json}", json.dumps(f, indent=1)),
                                      opts, args.think)
                text = resp["message"]["content"].strip()
                log({"workload": "w1", "item": f["fighter_id"], "seed": seed, **row,
                     **prose_metrics(text, f, 150, 250), "output": text})

    if "w2" in workloads:
        system, user_t = read(f"prompts/w2_preview_system{pv}.txt"), read("prompts/w2_preview_user.txt")
        for m in fx["matchups"]:
            for seed in seeds:
                opts = {**base, "temperature": 0.4, "seed": seed,
                        "num_predict": 1400 if args.think else 900}
                resp, row = gen_prose(args.model, system,
                                      user_t.replace("{matchup_json}", json.dumps(m, indent=1)),
                                      opts, args.think)
                text = resp["message"]["content"].strip()
                log({"workload": "w2", "item": m["matchup_id"], "seed": seed, **row,
                     **prose_metrics(text, m, 200, 400), "output": text})

    if "w3" in workloads:
        system, user_t = read("prompts/w3_extract_system.txt"), read("prompts/w3_extract_user.txt")
        for it in fx["news"]:
            opts = {**base, "temperature": 0, "seed": 1, "num_predict": 300}
            with oc.Sampler() as s:
                resp = oc.chat(args.model, [{"role": "system", "content": system},
                                            {"role": "user", "content": user_t.replace("{text}", it["text"])}],
                               options=opts, fmt=W3_SCHEMA)
            raw = resp["message"]["content"]
            log({"workload": "w3", "item": it["id"], **oc.timings(resp), "wall_s": resp["_wall_s"],
                 **s.summary(), **score_extraction(raw, it["gold"]), "output": raw})

    if "w4" in workloads:
        if "tools" not in (result["model_info"].get("capabilities") or []):
            print("model does not advertise tool support; skipping w4", flush=True)
        else:
            db = build_db(fx)
            for case in fx["qa"]:
                opts = {**base, "temperature": 0, "seed": 1, "num_predict": 400}
                try:
                    with oc.Sampler() as s:
                        row = run_qa_case(args.model, case, db, fx, opts)
                    row.update(s.summary())
                except Exception as e:
                    row = {"workload": "w4", "item": case["id"], "passed": False,
                           "problems": [f"exception: {str(e)[:200]}"]}
                log(row)

    result["finished"] = datetime.datetime.now().isoformat(timespec="seconds")
    save()
    if not args.keep_loaded:
        oc.unload(args.model)
    print("wrote", out_path)


if __name__ == "__main__":
    main()
