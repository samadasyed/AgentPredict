"""Minimal Ollama HTTP client + resource sampler (standard library only).

Shared by probe_offload.py and bench.py. Talks to a local Ollama server and
converts its nanosecond timing fields into tokens/s. The sampler polls
nvidia-smi, /proc/stat and the llama-server RSS in a background thread so each
request can be tagged with GPU power, GPU memory, CPU utilisation and host RAM.
"""
from __future__ import annotations

import contextlib
import json
import os
import subprocess
import threading
import time
import urllib.request

OLLAMA_URL = os.environ.get("OLLAMA_URL", "http://127.0.0.1:11434")


def _post(path: str, payload: dict, timeout: float = 1800.0) -> dict:
    req = urllib.request.Request(
        OLLAMA_URL + path,
        data=json.dumps(payload).encode(),
        headers={"Content-Type": "application/json"},
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read())


def _get(path: str, timeout: float = 30.0) -> dict:
    with urllib.request.urlopen(OLLAMA_URL + path, timeout=timeout) as resp:
        return json.loads(resp.read())


def timings(resp: dict) -> dict:
    """Normalise Ollama's timing fields (ns) into seconds and tokens/s."""
    ns = 1e9
    pe_n = resp.get("prompt_eval_count") or 0
    pe_d = (resp.get("prompt_eval_duration") or 0) / ns
    ev_n = resp.get("eval_count") or 0
    ev_d = (resp.get("eval_duration") or 0) / ns
    return {
        "total_s": round((resp.get("total_duration") or 0) / ns, 3),
        "load_s": round((resp.get("load_duration") or 0) / ns, 3),
        "prompt_tokens": pe_n,
        "prompt_eval_s": round(pe_d, 3),
        "prompt_tps": round(pe_n / pe_d, 2) if pe_d > 0 else None,
        "output_tokens": ev_n,
        "eval_s": round(ev_d, 3),
        "gen_tps": round(ev_n / ev_d, 2) if ev_d > 0 else None,
        "done_reason": resp.get("done_reason"),
    }


def chat(model: str, messages: list, *, options: dict | None = None, fmt=None,
         tools: list | None = None, think=False, keep_alive: str = "10m") -> dict:
    """One non-streaming /api/chat call. Returns the raw response + wall time."""
    payload = {"model": model, "messages": messages, "stream": False,
               "keep_alive": keep_alive, "options": options or {}}
    if think is not None:
        payload["think"] = think
    if fmt is not None:
        payload["format"] = fmt
    if tools:
        payload["tools"] = tools
    t0 = time.monotonic()
    try:
        resp = _post("/api/chat", payload)
    except urllib.error.HTTPError as e:  # e.g. model does not support think/tools
        body = e.read().decode(errors="replace")
        if think is not None and "think" in body.lower():
            payload.pop("think", None)
            t0 = time.monotonic()
            resp = _post("/api/chat", payload)
        else:
            raise RuntimeError(f"HTTP {e.code}: {body[:400]}") from None
    resp["_wall_s"] = round(time.monotonic() - t0, 3)
    return resp


def unload(model: str) -> None:
    """Ask Ollama to evict the model now (same effect as `ollama stop`)."""
    with contextlib.suppress(Exception):
        _post("/api/generate", {"model": model, "keep_alive": 0}, timeout=120)
    for _ in range(60):  # wait until the runner is really gone
        if not any(m.get("name") == model for m in ps()):
            return
        time.sleep(0.5)


def ps() -> list:
    return _get("/api/ps").get("models", [])


def ps_entry(model: str) -> dict:
    for m in ps():
        if m.get("name") == model or m.get("model") == model:
            size, vram = m.get("size", 0), m.get("size_vram", 0)
            return {"size_gb": round(size / 2**30, 2),
                    "size_vram_gb": round(vram / 2**30, 2),
                    "gpu_fraction": round(vram / size, 3) if size else None,
                    "context_length": m.get("context_length")}
    return {}


def show(model: str) -> dict:
    d = _post("/api/show", {"model": model}, timeout=60)
    return {"details": d.get("details"), "capabilities": d.get("capabilities")}


# --------------------------------------------------------------------------
# Resource sampling
# --------------------------------------------------------------------------

def _cpu_times():
    with open("/proc/stat") as f:
        parts = f.readline().split()[1:]
    vals = list(map(int, parts))
    idle = vals[3] + vals[4]
    return sum(vals), idle


def _runner_rss_mb() -> float:
    """Resident memory of Ollama's llama-server runner process(es), in MiB."""
    try:
        out = subprocess.run(["ps", "-o", "rss=", "-C", "llama-server"],
                             capture_output=True, text=True, timeout=5).stdout
        return round(sum(int(x) for x in out.split()) / 1024, 0)
    except Exception:
        return 0.0


def _runner_cpu_seconds() -> float:
    """Total CPU time (user+system, all threads) used so far by llama-server."""
    total = 0.0
    try:
        pids = subprocess.run(["pgrep", "-x", "llama-server"], capture_output=True,
                              text=True, timeout=5).stdout.split()
        for pid in pids:
            with open(f"/proc/{pid}/stat") as f:
                fields = f.read().rsplit(")", 1)[1].split()
            total += (int(fields[11]) + int(fields[12])) / os.sysconf("SC_CLK_TCK")
    except Exception:
        pass
    return total


def _gpu_sample():
    try:
        out = subprocess.run(
            ["nvidia-smi", "--query-gpu=utilization.gpu,memory.used,power.draw",
             "--format=csv,noheader,nounits"],
            capture_output=True, text=True, timeout=5).stdout.strip().splitlines()[0]
        util, mem, power = [float(x) for x in out.split(",")]
        return util, mem, power
    except Exception:
        return None


class Sampler:
    """Background sampler: GPU util/mem/power, whole-machine CPU util, runner RSS."""

    def __init__(self, interval: float = 1.0):
        self.interval = interval
        self._stop = threading.Event()
        self._thread = None
        self.gpu = []
        self.cpu = []
        self.rss = []
        self.runner_cores = None

    def __enter__(self):
        self._stop.clear()
        self._t0 = time.monotonic()
        self._cpu0 = _runner_cpu_seconds()
        self._thread = threading.Thread(target=self._run, daemon=True)
        self._thread.start()
        return self

    def __exit__(self, *exc):
        dt = time.monotonic() - self._t0
        dcpu = _runner_cpu_seconds() - self._cpu0
        # Average number of CPU cores the runner kept busy during the request.
        # Unlike machine-wide utilisation this ignores other workloads on the host.
        self.runner_cores = round(dcpu / dt, 2) if dt > 0 and dcpu >= 0 else None
        self._stop.set()
        self._thread.join(timeout=10)

    def _run(self):
        prev = _cpu_times()
        while not self._stop.wait(self.interval):
            g = _gpu_sample()
            if g:
                self.gpu.append(g)
            cur = _cpu_times()
            dt, di = cur[0] - prev[0], cur[1] - prev[1]
            if dt > 0:
                self.cpu.append(100.0 * (1 - di / dt))
            prev = cur
            self.rss.append(_runner_rss_mb())

    def summary(self) -> dict:
        def avg(xs):
            return round(sum(xs) / len(xs), 1) if xs else None
        return {
            "samples": len(self.cpu),
            "gpu_util_avg_pct": avg([g[0] for g in self.gpu]),
            "gpu_mem_max_mib": max([g[1] for g in self.gpu], default=None),
            "gpu_power_avg_w": avg([g[2] for g in self.gpu]),
            "gpu_power_max_w": max([g[2] for g in self.gpu], default=None),
            "cpu_util_avg_pct": avg(self.cpu),
            "runner_cpu_cores_avg": getattr(self, "runner_cores", None),
            "runner_rss_max_mib": max(self.rss, default=None),
        }
