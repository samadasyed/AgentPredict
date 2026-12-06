# Local inference benchmark

Measures what LLM workloads this server (i7-5960X, 62 GB RAM, Quadro M4000 8 GB,
Ollama) can run locally for AgentPredictMMA. The write-up with results and the
routing recommendation is in `docs/research/local-inference.md`.

Everything here is standard-library Python 3 talking to Ollama's HTTP API on
`127.0.0.1:11434`. No model weights, secrets, or product data live in this
directory. **All fixtures are synthetic** (real fighter names with numbers
written from memory or invented; fictional news items) and must not be
published or imported.

## Layout

| Path | What |
|---|---|
| `ollama_client.py` | Minimal Ollama client; converts timing fields to tokens/s; background sampler for GPU power/memory (`nvidia-smi`), machine CPU utilisation (`/proc/stat`), and the `llama-server` runner's RSS and CPU time |
| `probe_offload.py` | GPU vs partial vs CPU-only offload probe for one model (cold + warm request each) |
| `bench.py` | The four workloads (W1 scouting report, W2 matchup preview, W3 JSON extraction with a schema, W4 tool-calling Q&A over in-memory SQLite) with automatic checks |
| `summarize.py` | Aggregates results, writes sample outputs, computes electricity vs hosted-API cost |
| `prompts/` | System and user prompt templates per workload; `*.v2.txt` are the stricter W1/W2 system prompts |
| `template_baseline.py` | Rule-based W1 report with no LLM (fallback tier and comparison point) |
| `fixtures/` | `fighters.json` (4 profiles, 2 matchups with model probabilities), `news_items.json` (12 labelled paragraphs), `qa_cases.json` (8 questions with expected answers) |
| `results/<model>.json` | Every request: output text, timings, resource samples, automatic checks |
| `results/probe_<model>.json` | Offload probe rows |
| `results/summary.{json,csv}` | Per model x workload aggregates |
| `results/economics.json` | Cost per 1,000 generations, weekly and backfill cost, local vs hosted |
| `results/quality_review.json` | Hand-scored rubric results (written by the reviewer, not by a script) |
| `results/samples/<model>.md` | Human-readable outputs for every request |

## Reproduce

```bash
cd research/local_inference
export PYTHONDONTWRITEBYTECODE=1

# 1. GPU vs CPU for one model (unloads the model between configurations)
python3 probe_offload.py gemma4:12b-it-qat --configs auto,gpu_all,partial,cpu,cpu_16t
python3 probe_offload.py gemma4:26b-a4b-it-qat --configs auto,cpu

# 2. Workload benchmark, one model at a time (sequential requests, unloads at the end)
python3 bench.py gemma4:12b-it-qat
python3 bench.py gemma4:26b-a4b-it-qat
python3 bench.py gemma4:26b-a4b-it-qat --num-gpu 0 --tag cpu --seeds 11 --workloads w1,w2,w3
python3 bench.py gemma4:26b-a4b-it-qat --prompt-variant v2 --tag prompt-v2 --workloads w1,w2
python3 bench.py qwen3.5:9b --opt presence_penalty=0 --tag pp0     # also qwen3.5:4b
python3 bench.py qwen3.5:9b --opt presence_penalty=0 --think --tag pp0-think --seeds 11 --workloads w1

# 3. Aggregate, write samples, compute economics
python3 summarize.py

# Deterministic no-LLM baseline for W1
python3 template_baseline.py
```

These are the commands behind the files in `results/`. Three result files are
partial on purpose and carry a `note` field: `qwen3.5_9b__modelfile-defaults`
(W1 only, run with the Modelfile's `presence_penalty=1.5` and stopped once the
damage was clear), `qwen3.5_9b__pp0-think` (one item; thinking consumed the
whole token budget), and the CPU-only run (one seed). The two Qwen models were
deleted after the study; `ollama pull qwen3.5:9b` / `qwen3.5:4b` restores them.

Useful `bench.py` flags: `--opt KEY=VALUE` (any Ollama option, repeatable),
`--num-gpu N` (0 = CPU only), `--prompt-variant v2` (uses
`prompts/<name>.v2.txt` for W1/W2), `--think`, `--seeds`, `--workloads`, `--tag`.

Runs are sequential on purpose: the Ollama service on this host is configured
with `OLLAMA_NUM_PARALLEL=1` and `OLLAMA_MAX_LOADED_MODELS=1` and is shared, so
a benchmark evicts whatever model another client had loaded. Check `ollama ps`
is empty before starting, and do not run it while something else depends on
Ollama.

## What the automatic checks do and do not prove

- **W1/W2 `numbers_ungrounded`**: every numeric token in the output is looked up
  in the source JSON (plus allowed derivations: probability as percent, its
  complement, same-statistic A-minus-B differences, model-vs-market gap).
  Anything else is *flagged for manual review*. It does not catch numbers
  written as words, grounded numbers attached to the wrong statistic or the
  wrong fighter, or non-numeric fabrications. Those are counted by hand in
  `results/quality_review.json`.
- **W3**: `json_valid` (parses), `schema_valid` (keys, types, enums match the
  schema passed to Ollama's `format`), and field accuracy against hand labels.
  Six "critical" fields are scored strictly; four subjective ones are reported
  separately. Twelve items is a smoke test, not a reliability estimate.
- **W4**: a case passes when the expected tool was called, the last tool call
  executed, and the final answer contains the expected values and none of the
  forbidden ones. Eight cases cannot establish production reliability.
- **Power**: GPU watts are measured; CPU package watts are *estimated* from
  the `llama-server` process's CPU time (busy cores out of 8) because RAPL
  counters are root-only on this host. Constants are at the top of
  `summarize.py`. Runs made before the per-process measurement was added take
  their core count from the matching `probe_<model>.json`.
- **Timing**: a request that repeats the previous prompt with another seed is
  served from the prompt cache; `summarize.py` excludes those rows from wall
  time and prompt tokens/s (`n_timed` in the summary).
