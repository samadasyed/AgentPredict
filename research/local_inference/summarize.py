#!/usr/bin/env python3
"""Aggregate results/<model>.json files into summary.json / summary.csv,
write readable sample outputs to results/samples/, and compute the
electricity-vs-hosted-API economics.

Usage:  python3 summarize.py
"""
from __future__ import annotations

import csv
import json
import pathlib
import statistics as st

import bench

HERE = pathlib.Path(__file__).parent
RES = HERE / "results"

# ---- power model -----------------------------------------------------------
# GPU power is measured (nvidia-smi power.draw, 1 Hz). CPU package power is NOT
# measurable here (RAPL energy_uj is root-only, no perf/turbostat), so it is
# estimated from the measured CPU time of the llama-server process: N busy
# cores out of 8 physical cores -> idle + N/8 of the idle-to-TDP range.
# This is a linear approximation; real package power is somewhat front-loaded
# (the first busy cores cost more than the last), so treat it as +/-30 %.
GPU_IDLE_W = 14.0     # measured: nvidia-smi at idle (P8)
CPU_IDLE_W = 20.0     # estimate: Haswell-E package at idle
CPU_FULL_W = 140.0    # i7-5960X TDP (stock, no overclock assumed)
PLATFORM_W = 45.0     # estimate: X99 board, 62 GB DDR4, drives, fans
PSU_EFF = 0.87        # estimate: 80+ Gold-class supply at low/mid load
USD_PER_KWH = 0.15

# ---- hosted prices, USD per 1M tokens (input, output), fetched 2026-12-05 ---
# Sources are listed in docs/research/local-inference.md. Batch = 50 % off.
HOSTED = {
    "Claude Haiku 5.5":        (0.10, 0.50),
    "GPT-6 Luna":              (0.10, 0.50),
    "GPT-5 nano":              (0.05, 0.40),
    "Gemini 2.5 Flash-Lite":   (0.10, 0.40),
    "Gemini 3.5 Flash-Lite":   (0.30, 2.50),
    "Gemini 3.8 Flash":        (0.75, 3.75),
    "Claude Sonnet 5.5":       (2.00, 10.00),
}
# Hosted tokenizers differ from the local ones; newer Claude models are
# documented as producing ~30 % more tokens for the same text. A flat 1.3x
# multiplier is applied to all hosted token counts to stay conservative.
HOSTED_TOKEN_FACTOR = 1.3

# ---- volumes ---------------------------------------------------------------
WEEKLY = {"w1": 30, "w2": 15, "w3": 60}        # 60 news items/week is an assumption
BACKFILL = {"w1": 2000}                         # upper end of the 1,000-2,000 range


PHYSICAL_CORES = 8


def cpu_watts(runner_cores: float | None) -> float:
    """Estimated package power from the number of cores the runner keeps busy
    (measured from /proc/<pid>/stat, so other workloads on the host are excluded)."""
    u = min(1.0, (runner_cores or 0.0) / PHYSICAL_CORES)
    return CPU_IDLE_W + (CPU_FULL_W - CPU_IDLE_W) * u


def runner_cores_for(d: dict, rows: list) -> float | None:
    """Runner CPU cores for this run: measured in the run itself when available,
    otherwise taken from the offload probe of the same model and placement."""
    vals = [r["runner_cpu_cores_avg"] for r in rows if r.get("runner_cpu_cores_avg") is not None]
    if vals:
        return round(st.mean(vals), 2)
    probe = RES / f"probe_{bench.slug(d['model'])}.json"
    if probe.exists():
        cfg = "cpu" if d.get("options", {}).get("num_gpu") == 0 else "auto"
        vals = [r["runner_cpu_cores_avg"] for r in json.loads(probe.read_text())
                if r.get("config") == cfg and r.get("runner_cpu_cores_avg") is not None]
        if vals:
            return round(st.mean(vals), 2)
    return None


def wall_watts(gpu_w: float | None, runner_cores: float | None) -> tuple[float, float]:
    """(marginal, fully-attributed) power at the wall socket."""
    g = gpu_w if gpu_w is not None else GPU_IDLE_W
    c = cpu_watts(runner_cores)
    marginal = (max(0.0, g - GPU_IDLE_W) + (c - CPU_IDLE_W)) / PSU_EFF
    full = (g + c + PLATFORM_W) / PSU_EFF
    return marginal, full


def mean(xs):
    xs = [x for x in xs if x is not None]
    return round(st.mean(xs), 2) if xs else None


def load_rescored(path: pathlib.Path) -> dict:
    """Load a results file and recompute the W1/W2 text checks from the stored
    outputs, so a fix to the checker applies to runs made before the fix."""
    d = json.loads(path.read_text())
    fx = bench.load_fixtures()
    src = {f["fighter_id"]: (f, 150, 250) for f in fx["fighters"]}
    src.update({m["matchup_id"]: (m, 200, 400) for m in fx["matchups"]})
    for r in d["rows"]:
        if r.get("workload") in ("w1", "w2") and "output" in r:
            source, lo, hi = src[r["item"]]
            r.update(bench.prose_metrics(r["output"], source, lo, hi))
        # Same prompt re-sent with another seed is served from the prompt cache:
        # its wall time and prompt tokens/s do not represent a fresh item.
        r["prompt_cached"] = bool((r.get("prompt_tokens") or 0) > 300
                                  and (r.get("prompt_eval_s") or 0) < 1.5
                                  and r.get("workload") in ("w1", "w2"))
    return d


def summarize_file(path: pathlib.Path) -> list[dict]:
    d = load_rescored(path)
    label = d["model"] + (f" [{d['tag']}]" if d.get("tag") else "")
    out = []
    for w in ("w1", "w2", "w3", "w4"):
        rows = [r for r in d["rows"] if r.get("workload") == w]
        if not rows:
            continue
        fresh = [r for r in rows if not r.get("prompt_cached")] or rows
        wall = mean([r.get("wall_s") for r in fresh])
        gpu_w = mean([r.get("gpu_power_avg_w") for r in rows])
        cpu_u = mean([r.get("cpu_util_avg_pct") for r in rows])
        cores = runner_cores_for(d, rows)
        marg_w, full_w = wall_watts(gpu_w, cores)
        s = {
            "model": label, "workload": w, "n": len(rows),
            "gpu_fraction": d.get("load", {}).get("gpu_fraction"),
            "load_s": d.get("load", {}).get("load_s"),
            "gpu_mem_mib": d.get("load", {}).get("gpu_mem_max_mib"),
            "wall_s_mean": wall,
            "wall_s_max": max([r.get("wall_s") or 0 for r in rows]),
            "n_timed": len(fresh),
            "prompt_tokens_mean": mean([r.get("prompt_tokens") for r in rows]),
            "output_tokens_mean": mean([r.get("output_tokens") for r in rows]),
            "prompt_tps_mean": mean([r.get("prompt_tps") for r in fresh]),
            "gen_tps_mean": mean([r.get("gen_tps") for r in rows]),
            "gpu_power_w": gpu_w, "machine_cpu_util_pct": cpu_u,
            "runner_cpu_cores": cores,
            "est_cpu_power_w": round(cpu_watts(cores), 0),
            "wall_power_marginal_w": round(marg_w, 0),
            "wall_power_full_w": round(full_w, 0),
        }
        if wall:
            s["usd_per_1000_marginal"] = round(wall * marg_w / 3600 * USD_PER_KWH, 4)
            s["usd_per_1000_full"] = round(wall * full_w / 3600 * USD_PER_KWH, 4)
        if w in ("w1", "w2"):
            s["words_mean"] = mean([r["words"] for r in rows])
            s["length_ok_rate"] = round(sum(r["length_ok"] for r in rows) / len(rows), 2)
            s["markdown_rate"] = round(sum(r["markdown"] for r in rows) / len(rows), 2)
            s["numbers_stated"] = sum(r["numbers_stated"] for r in rows)
            s["numbers_auto_flagged"] = sum(len(r["numbers_ungrounded"]) for r in rows)
        if w == "w3":
            s["json_valid_rate"] = round(sum(r["json_valid"] for r in rows) / len(rows), 2)
            s["schema_valid_rate"] = round(sum(r["schema_valid"] for r in rows) / len(rows), 2)
            cc = sum(r.get("critical_correct", 0) for r in rows)
            ct = len(rows) * 6
            s["critical_field_acc"] = round(cc / ct, 3)
            s["items_all_critical_correct"] = sum(bool(r.get("all_critical_correct")) for r in rows)
            s["soft_field_acc"] = round(sum(r.get("soft_correct", 0) for r in rows) / (len(rows) * 4), 3)
        if w == "w4":
            s["pass_rate"] = round(sum(bool(r.get("passed")) for r in rows) / len(rows), 2)
            s["passed"] = sum(bool(r.get("passed")) for r in rows)
            s["malformed_calls"] = sum(r.get("malformed_calls", 0) for r in rows)
            s["first_turn_s_median"] = round(st.median(
                [r["first_turn_s"] for r in rows if r.get("first_turn_s")] or [0]), 2)
        out.append(s)
    return out


def write_samples(path: pathlib.Path) -> None:
    d = load_rescored(path)
    label = d["model"] + (f" [{d['tag']}]" if d.get("tag") else "")
    lines = [f"# Sample outputs: {label}", "",
             "Generated by bench.py from synthetic fixtures. Not for publication.", ""]
    for r in d["rows"]:
        w = r.get("workload")
        if w in ("w1", "w2"):
            lines += [f"## {w.upper()} {r['item']} seed={r['seed']}",
                      f"_words={r['words']} length_ok={r['length_ok']} "
                      f"gen_tps={r.get('gen_tps')} wall_s={r.get('wall_s')} "
                      f"auto-flagged numbers={r['numbers_ungrounded']}_", "", r["output"], ""]
        elif w == "w3":
            lines += [f"## W3 {r['item']}",
                      f"_schema_valid={r.get('schema_valid')} wrong_fields={r.get('wrong_fields')} "
                      f"wall_s={r.get('wall_s')}_", "", "```json", r.get("output", ""), "```", ""]
        elif w == "w4":
            lines += [f"## W4 {r['item']}: {r.get('question', '')}",
                      f"_passed={r.get('passed')} problems={r.get('problems')} "
                      f"rounds={r.get('rounds')} wall_s={r.get('wall_s')}_", ""]
            for c in r.get("tool_calls", []):
                lines.append(f"- call `{c['name']}({json.dumps(c['arguments'])})` -> `{c['result'][:200]}`")
            lines += ["", f"Answer: {r.get('answer', '')}", ""]
    (RES / "samples" / (path.stem + ".md")).write_text("\n".join(lines))


def economics(summary: list[dict]) -> dict:
    by = {(s["model"], s["workload"]): s for s in summary}
    models = sorted({s["model"] for s in summary})
    local = {}
    for m in models:
        entry = {}
        for scope, vols in (("weekly", WEEKLY), ("backfill", BACKFILL)):
            secs = marg = full = 0.0
            ok = True
            for w, n in vols.items():
                s = by.get((m, w))
                if not s or not s.get("wall_s_mean"):
                    ok = False
                    break
                secs += n * s["wall_s_mean"]
                marg += n * s["usd_per_1000_marginal"] / 1000
                full += n * s["usd_per_1000_full"] / 1000
            if ok:
                entry[scope] = {"hours": round(secs / 3600, 2),
                                "usd_marginal": round(marg, 4), "usd_full": round(full, 4)}
        if "weekly" in entry:          # skip partial runs (W1-only diagnostics)
            local[m] = entry
    # Token volumes for hosted pricing: take the reference model's measured
    # prompt/output token counts (largest-context local tokenizer is close enough).
    ref = next((m for m in models if (m, "w1") in by and (m, "w2") in by and (m, "w3") in by), None)
    hosted = {}
    if ref:
        def tokens(vols):
            tin = sum(n * by[(ref, w)]["prompt_tokens_mean"] for w, n in vols.items())
            tout = sum(n * by[(ref, w)]["output_tokens_mean"] for w, n in vols.items())
            return tin * HOSTED_TOKEN_FACTOR, tout * HOSTED_TOKEN_FACTOR
        wk_in, wk_out = tokens(WEEKLY)
        bf_in, bf_out = tokens(BACKFILL)
        per1k = {w: (by[(ref, w)]["prompt_tokens_mean"] * HOSTED_TOKEN_FACTOR * 1000,
                     by[(ref, w)]["output_tokens_mean"] * HOSTED_TOKEN_FACTOR * 1000)
                 for w in ("w1", "w2", "w3", "w4") if (ref, w) in by}
        for name, (pin, pout) in HOSTED.items():
            hosted[name] = {
                "usd_per_mtok_in": pin, "usd_per_mtok_out": pout,
                "weekly_usd": round((wk_in * pin + wk_out * pout) / 1e6, 4),
                "yearly_usd": round(52 * (wk_in * pin + wk_out * pout) / 1e6, 2),
                "backfill_usd": round((bf_in * pin + bf_out * pout) / 1e6, 3),
                "backfill_usd_batch": round((bf_in * pin + bf_out * pout) / 2e6, 3),
                **{f"usd_per_1000_{w}": round((i * pin + o * pout) / 1e6, 3)
                   for w, (i, o) in per1k.items()},
            }
        hosted["_token_basis"] = {
            "reference_model": ref, "hosted_token_factor": HOSTED_TOKEN_FACTOR,
            "weekly_tokens_in": round(wk_in), "weekly_tokens_out": round(wk_out),
            "backfill_tokens_in": round(bf_in), "backfill_tokens_out": round(bf_out)}
    return {"assumptions": {
        "usd_per_kwh": USD_PER_KWH, "gpu_idle_w": GPU_IDLE_W, "cpu_idle_w": CPU_IDLE_W,
        "cpu_full_w": CPU_FULL_W, "platform_w": PLATFORM_W, "psu_efficiency": PSU_EFF,
        "weekly_volume": WEEKLY, "backfill_volume": BACKFILL,
        "cpu_power": "estimated from llama-server CPU time (busy cores / 8); RAPL not readable without root",
        "marginal": "power above idle (the server is on anyway)",
        "full": "GPU + CPU package + platform, all attributed to the job"},
        "local": local, "hosted": hosted}


def main() -> None:
    files = sorted(p for p in RES.glob("*.json")
                   if not p.name.startswith(("summary", "probe_", "quality", "economics")))
    summary = []
    for p in files:
        summary += summarize_file(p)
        write_samples(p)
    (RES / "summary.json").write_text(json.dumps(summary, indent=1))
    cols = []
    for s in summary:
        for k in s:
            if k not in cols:
                cols.append(k)
    with open(RES / "summary.csv", "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=cols)
        w.writeheader()
        w.writerows(summary)
    eco = economics(summary)
    (RES / "economics.json").write_text(json.dumps(eco, indent=1))
    for s in summary:
        print({k: s.get(k) for k in ("model", "workload", "n", "wall_s_mean", "gen_tps_mean",
                                     "prompt_tps_mean", "usd_per_1000_marginal", "usd_per_1000_full",
                                     "length_ok_rate", "numbers_auto_flagged", "schema_valid_rate",
                                     "critical_field_acc", "pass_rate") if s.get(k) is not None})
    print(json.dumps(eco, indent=1))


if __name__ == "__main__":
    main()
