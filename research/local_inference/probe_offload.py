#!/usr/bin/env python3
"""Probe GPU vs CPU vs partial offload for one Ollama model.

For each offload configuration the model is unloaded, then one cold request
(includes model load) and one warm request are sent, using the real W1
scouting-report prompt. Records Ollama's timing fields, `ollama ps` placement,
nvidia-smi memory/power, machine CPU utilisation and runner RSS.

Usage:
    python3 probe_offload.py MODEL [--configs auto,gpu_all,partial,cpu]
"""
from __future__ import annotations

import argparse
import json
import pathlib
import time

import ollama_client as oc

HERE = pathlib.Path(__file__).parent
CONFIGS = {
    "auto": {},                       # let Ollama fit layers to free VRAM
    "gpu_all": {"num_gpu": 999},      # force every layer onto the GPU
    "partial": {"num_gpu": 24},       # roughly half the layers on GPU
    "cpu": {"num_gpu": 0},            # CPU only, default threads (8 physical)
    "cpu_16t": {"num_gpu": 0, "num_thread": 16},  # CPU only, all hyperthreads
}


def w1_messages(fighter: dict) -> list:
    system = (HERE / "prompts/w1_scouting_system.txt").read_text().strip()
    user = (HERE / "prompts/w1_scouting_user.txt").read_text().strip()
    return [{"role": "system", "content": system},
            {"role": "user", "content": user.replace(
                "{profile_json}", json.dumps(fighter, indent=1))}]


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("model")
    ap.add_argument("--configs", default="auto,gpu_all,partial,cpu")
    ap.add_argument("--num-predict", type=int, default=220)
    ap.add_argument("--out", default=None)
    args = ap.parse_args()

    fighters = json.loads((HERE / "fixtures/fighters.json").read_text())["fighters"]
    rows = []
    for name in args.configs.split(","):
        extra = CONFIGS[name]
        oc.unload(args.model)
        time.sleep(2)
        for phase, fighter in (("cold", fighters[0]), ("warm", fighters[1])):
            opts = {"temperature": 0.3, "seed": 7, "num_ctx": 4096,
                    "num_predict": args.num_predict, **extra}
            row = {"model": args.model, "config": name, "phase": phase,
                   "options": extra}
            try:
                with oc.Sampler() as s:
                    resp = oc.chat(args.model, w1_messages(fighter), options=opts)
                row.update(oc.timings(resp))
                row["wall_s"] = resp["_wall_s"]
                row.update(s.summary())
                row.update(oc.ps_entry(args.model))
            except Exception as e:  # e.g. CUDA out of memory when forcing layers
                row["error"] = str(e)[:300]
            rows.append(row)
            print(json.dumps(row), flush=True)
            if "error" in row:
                break
    oc.unload(args.model)
    out = pathlib.Path(args.out) if args.out else (
        HERE / "results" / f"probe_{args.model.replace(':', '_').replace('/', '_')}.json")
    out.write_text(json.dumps(rows, indent=1))
    print("wrote", out)


if __name__ == "__main__":
    main()
