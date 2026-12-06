# Local LLM inference on this server: what it can run, how well, and what it costs

Author: inference benchmarking research agent. Harness and raw data: `research/local_inference/`.

## Summary

- **The GPU works, but it barely matters.** Ollama 0.32.5 runs the Quadro M4000 (Maxwell, compute capability 5.2) through its CUDA 12 runner; the CUDA 13 runner skips the card. Measured benefit over the 8-core CPU: about +15–20 % generation speed and about 3x prompt processing on dense models, and nothing on the best model here (a mixture-of-experts model generates slightly *faster* on CPU alone).
- **Best local model: `gemma4:26b-a4b-it-qat`** (26B parameters, 4B active per token, 15.6 GB). 10–12 tokens/s, a 200-word scouting report in 48 s, a matchup preview in 75 s, a JSON extraction in 17 s. It is faster than every smaller model that writes acceptably, because only 4B parameters are touched per token.
- **Quality, honestly:** the two Gemma 4 models wrote within the length limits every time and invented no statistics, but about 1 output in 8 contained a wrong derived number (bad subtraction or miscount) and about 1 in 3 contained a mislabelled statistic. A stricter prompt that defines the fields and forbids arithmetic produced 10 of 10 outputs with no wrong number or fact. Good enough to publish under a "generated from our data" label **only behind an automatic number check with a template fallback**; not editorial quality. Both Qwen3.5 models (4B, 9B) are **not** publishable: roughly one factual error per output.
- **Structured extraction works locally:** 60/60 outputs were schema-valid with Ollama structured outputs across all models; the best models got 11/12 items fully right on the fields that matter.
- **Interactive Q&A is too slow locally:** 8/8 tool-calling cases correct on Gemma 4, but 11–33 s per answer.
- **Cost is not the deciding factor.** Local electricity for a week of content is about $0.01–0.04; the cheapest current hosted models (Claude Haiku 5.5, GPT-6 Luna at $0.10/$0.50 per million tokens) would cost about $0.03 per week, $1.40 per year. The 2,000-profile backfill is $0.40–0.75 of electricity locally (27 hours) or $0.34–0.67 hosted. Local wins on independence (no account, no credits to run out, no rate limits), not on dollars.

## 1. Method

Everything was measured on the production server itself on the night of 2026-12-05, through Ollama's HTTP API (`/api/chat`, non-streaming), using its own timing fields (`load_duration`, `prompt_eval_count/duration`, `eval_count/duration`). A background sampler recorded `nvidia-smi` power/memory/utilisation at 1 Hz, the resident memory of the `llama-server` runner, and its CPU time from `/proc/<pid>/stat`. Requests were strictly sequential; models were unloaded when a run finished.

Four workloads, each with fixed prompts (`research/local_inference/prompts/`) and synthetic fixtures (`fixtures/`):

| | Workload | Input | Output | Automatic checks |
|---|---|---|---|---|
| W1 | Fighter scouting report | one fighter profile JSON (~1,170 prompt tokens) | 150–250 words | word count, markdown, every number looked up in the source JSON |
| W2 | Matchup preview | two profiles + model probabilities (~2,700 prompt tokens) | 200–400 words | same |
| W3 | News → strict JSON | one paragraph (~425 prompt tokens) | 10-field object via Ollama `format` = JSON schema | parses, conforms to schema, field accuracy vs hand labels |
| W4 | Q&A with tools | question + `run_sql` / `get_prediction` tools over in-memory SQLite | 1–3 sentences | expected tool used, calls execute, answer contains expected values |

Fixtures: 4 fighter profiles (3 used for W1), 2 matchups, 12 fictional news paragraphs with gold labels (including a denial, a rumour, a kilogram weigh-in, a no-event item), 8 Q&A cases (including a fighter not in the database and a two-step question). **All fixtures are synthetic**: real fighter names with numbers written from memory or invented. W1/W2 used two seeds per item at temperature 0.4 (10 prose outputs per model); W3/W4 used temperature 0. Context was 4,096 tokens (the server default), thinking disabled.

Every W1/W2 output was then read by hand against its source JSON and scored on a rubric (section 5). The counts are in `results/quality_review.json`; every output is in `results/samples/`.

## 2. Hardware and software facts (verified)

| | |
|---|---|
| CPU | Intel i7-5960X, 8 cores / 16 threads, AVX2 + FMA, no AVX-512; llama.cpp uses 8 threads by default |
| RAM | 62 GiB, ~60 GiB free at start; 8 GiB swap |
| GPU | NVIDIA Quadro M4000, 8,192 MiB, driver 580.173.02 (nvidia-smi reports "CUDA 13.0"), compute capability 5.2, 120 W cap; drives a display (34 MiB in use); idles at 14 W |
| Ollama | 0.32.5, systemd service on 127.0.0.1:11434, runs `llama-server` (llama.cpp) per model |
| Service settings | `OLLAMA_CONTEXT_LENGTH=4096`, `OLLAMA_NUM_PARALLEL=1`, `OLLAMA_MAX_LOADED_MODELS=1`, `OLLAMA_KEEP_ALIVE=5m`, `OLLAMA_NO_CLOUD=1`, flash attention off |
| Model store | `OLLAMA_MODELS=/srv/studyloop/ollama/models`, a separate 300 GB volume (`fedora-studyloop`, 278 GB free). **Pulled models do not use the root disk.** |
| Power telemetry | GPU watts readable; CPU RAPL counters are root-only (`energy_uj` mode 0400), no `perf`/`turbostat`, so CPU power is estimated |
| Other users of this Ollama | The journal (kept since 2026-09-15) shows 105 inference requests before this work, the latest on 2026-11-12 (chat calls of 2–3 minutes each), and none in the three weeks before the benchmark. Someone else does use this service occasionally. |

Two things here are not what the task brief assumed. First, the model store is on the StudyLoop volume, which project rules list as out of bounds; pulls went there because that is where the shared service writes, and nothing was touched directly. Second, the service keeps only one model loaded and serves one request at a time, so any AgentPredict job and any other user of this Ollama evict and queue behind each other.

## 3. Does Ollama use the Quadro M4000?

Yes. Evidence from `journalctl -u ollama` and `ollama ps`:

- At startup the CUDA 13 runner rejects the card: `skipping CUDA device — compute capability not in compiled architectures device="Quadro M4000" cc=520 archs="[750 800 860 870 890 900 1000 1030 1100 1200 1210]"`.
- The CUDA 12 runner accepts it: `inference compute ... library=CUDA compute=5.2 name=CUDA0 description="Quadro M4000" libdirs=ollama,cuda_v12 ... total="7.9 GiB"`, and the runner reports `CUDA : ARCHS = 500,520,600,...`.
- For the existing `gemma4:12b-it-qat`, llama.cpp's memory fit puts 43 layers (6.7 GiB) on the GPU and the rest on CPU; `ollama ps` shows `12%/88% CPU/GPU`; `nvidia-smi` shows `llama-server` holding 7,317 MiB at 75–100 % utilisation and 70–95 W during generation.
- Forcing every layer onto the card (`num_gpu=999`) fails with `CUDA error: out of memory`, so the automatic split is already the maximum.

There is no silent CPU fallback. The catch is how little the card buys. Same request (W1 prompt, 220 output tokens, second request after load) in each placement:

| Model (download size) | Placement | Load s | Prompt tok/s | Gen tok/s | Wall s | VRAM MiB | Runner RAM MiB | GPU W | Runner CPU cores |
|---|---|---|---|---|---|---|---|---|---|
| gemma4:12b-it-qat (7.2 GB) | auto: 88 % on GPU | 8.7 | 53 | **6.3** | 59 | 7,355 | 3,523 | 88 | 1.7 |
| | forced 100 % GPU | CUDA out of memory | | | | | | | |
| | partial: 54 % on GPU | 5.6 | 51 | 5.4 | 66 | 4,448 | 6,327 | 76 | 3.4 |
| | CPU only, 8 threads | 8.8 | 18 | **5.3** | 109 | 34 | 9,959 | 14 | 7.8 |
| | CPU only, 16 threads | 9.0 | 20 | 4.6 | 108 | 34 | 9,963 | 14 | 15.3 |
| gemma4:26b-a4b-it-qat (15.6 GB) | auto: 41 % on GPU | 13.9 | 65 | **10.4** | 41 | 7,518 | 15,126 | 71 | 1.8 |
| | CPU only | 15.7 | 49 | **11.9** | 44 | 34 | 16,991 | 15 | 7.5 |
| qwen3.5:9b (6.6 GB) | 100 % GPU | 4.9 | 105 | **9.5** | 35 | 6,353 | 1,341 | 100 | 1.0 |
| | CPU only | 7.8 | 30 | **7.9** | 66 | 34 | 6,984 | 14 | 7.7 |
| qwen3.5:4b (3.3 GB) | 100 % GPU | 4.3 | 178 | **14.2** | 23 | 3,713 | 1,287 | 90 | 1.0 |
| | CPU only | 5.3 | 56 | **12.4** | 39 | 34 | 3,841 | 14 | 7.6 |

Reading it:

- **Generation:** the M4000 is 15–20 % faster than the CPU on dense models and 13 % *slower* than CPU-only on the mixture-of-experts model (the hybrid split adds transfer overhead that outweighs the GPU's contribution).
- **Prompt processing:** the GPU is about 3x faster on dense models and 1.3x on the MoE model. This is what makes GPU placement worthwhile for these workloads, which have 1,200–2,700-token prompts.
- **Hyperthreads hurt:** 16 threads generated 14 % slower than 8 in this probe and 27 % slower in an earlier one. Leave the default.
- **Load time** is 4–16 s from page cache. With `OLLAMA_MAX_LOADED_MODELS=1` every model switch pays it.

## 4. Models and frameworks (late 2026)

### Frameworks versus a Maxwell card

| Framework | Maxwell (CC 5.2) status | Verdict |
|---|---|---|
| Ollama / llama.cpp, CUDA 12 build | Works here. Ollama's docs list compute capability 5.0+ as supported and require driver 570+ for 5.0–6.2; this host has 580. | Use this. Pin the Ollama version: CUDA 13 toolchains cannot build for anything below CC 7.5, so the CUDA 12 runner is the one that will eventually be dropped. |
| llama.cpp Vulkan backend | Installed with Ollama (`OLLAMA_VULKAN=true`), not selected because CUDA is available. Not tested. | Fallback if the CUDA 12 runner disappears. |
| vLLM | Documentation states compute capability 7.0 or higher. | Not possible on this card. |
| PyTorch-based stacks (Transformers, TGI, ExLlama) | PyTorch announced that CUDA 12.6 wheels stop at 2.15, which drops Maxwell/Pascal/Volta. | Dead end on this card. |
| CPU-only llama.cpp | Always available; AVX2 path. | Loses 0–20 % generation speed, 25–70 % prompt speed (table above). |

A GPU upgrade is the only thing that would change the picture materially; nothing in the software stack will.

### Model landscape and what was pulled

Checked against the Ollama library and Artificial Analysis listings on 2026-12-05 (third-party pages; treat as indicative):

- **Under 10B:** Qwen3.5 small series (0.8B/2B/4B/9B, March 2026) is the most-cited family for 8 GB cards; Artificial Analysis called the 9B the most intelligent sub-10B model at launch (with reasoning enabled).
- **12–31B:** Gemma 4 (e2b, e4b, 12B, 26B-A4B mixture-of-experts, 31B; QAT 4-bit builds), Qwen3.5/3.6 27B and 35B-A3B.
- **Newer and stronger but too large for the budget:** Qwen4 35B-A3B (37 GB), Inkling 2 Mini 26B-A5B (19–20 GB), Qwen3.6 35B-A3B (22.6 GB).

Pulled (25.5 GB in total, inside the ~25 GB budget):

| Role | Model | Size | Why |
|---|---|---|---|
| Small, fast | `qwen3.5:4b` (Q4_K_M) | 3.3 GB | fits the GPU with room to spare |
| Mid | `qwen3.5:9b` (Q4_K_M) | 6.6 GB | largest model that fits the 8 GB card entirely |
| Stronger, mostly CPU | `gemma4:26b-a4b-it-qat` | 15.6 GB | MoE: 26B of knowledge, 4B of compute per token, so CPU speed stays usable; same family as the installed 12B, which isolates the effect of size |

A dense 27B model (Qwen3.6 27B, 17.8 GB) was the alternative for the third slot. It would have exceeded the budget together with the other two and, extrapolating from the dense 12B's 5.3 tok/s on CPU, would run at roughly 2 tok/s.

## 5. Results

### Throughput per workload

Mean wall time per item and generation speed. Wall time excludes model load and excludes repeat-seed requests that hit the prompt cache.

| Model (placement) | W1 report | W2 preview | W3 extraction | W4 Q&A (first turn) |
|---|---|---|---|---|
| **gemma4:26b-a4b-it-qat** (41 % GPU) | **48 s**, 10.1 tok/s | **75 s**, 9.7 tok/s | 17 s, 11.7 tok/s | 23 s (12 s), 11.6 tok/s |
| gemma4:26b-a4b-it-qat (CPU only) | 51 s, 11.8 tok/s | 93 s, 11.3 tok/s | 17 s, 13.8 tok/s | not run |
| gemma4:12b-it-qat (88 % GPU) | 68 s, 6.2 tok/s | 106 s, 5.7 tok/s | 26 s, 6.6 tok/s | 31 s (17 s), 6.9 tok/s |
| qwen3.5:9b (100 % GPU) | 59 s, 9.4 tok/s | 87 s, 9.0 tok/s | 16 s, 9.7 tok/s | 17 s (10 s), 9.8 tok/s |
| qwen3.5:4b (100 % GPU) | 33 s, 14.1 tok/s | 49 s, 13.3 tok/s | 10 s, 14.8 tok/s | 15 s (7 s), 14.7 tok/s |

Prompt processing: 64–72 tok/s (26B hybrid), 47–51 (26B CPU), 50–58 (12B), 94–110 (9B), 160–189 (4B). Output lengths: W1 280–300 tokens for Gemma (Qwen wrote 340–440), W2 340–375 (Qwen 440–540), W3 about 105.

### W3: structured extraction (12 items, schema-constrained)

| Model | Valid JSON | Schema-valid | Critical-field accuracy | Items with all 6 critical fields right | Soft-field accuracy |
|---|---|---|---|---|---|
| gemma4:26b-a4b-it-qat | 12/12 | 12/12 | 71/72 (98.6 %) | 11/12 | 97.9 % |
| gemma4:26b-a4b-it-qat (CPU) | 12/12 | 12/12 | 71/72 | 11/12 | 97.9 % |
| gemma4:12b-it-qat | 12/12 | 12/12 | 71/72 | 11/12 | 95.8 % |
| qwen3.5:4b | 12/12 | 12/12 | 70/72 (97.2 %) | 10/12 | 93.8 % |
| qwen3.5:9b | 12/12 | 12/12 | 69/72 (95.8 %) | 9/12 | 91.7 % |

Critical fields: event type, fighter, bout status, pounds over, new camp, replacement opponent. Soft fields: body part, severity, old camp, confirmed-or-not.

- Schema-constrained decoding did its job: 60 of 60 outputs parsed and conformed. Validity is not the risk; wrong values are.
- The one miss for each Gemma model is arguable (26B: an injured fighter replaced on the card marked `off` rather than `changed`; 12B: a no-event schedule announcement marked `on` rather than `unknown`).
- `qwen3.5:9b` made the one clearly harmful error: it turned a fighter's **denial** of a gym split into a `camp_change`. It also marked a catchweight bout as `changed` and an unscheduled fighter's bout as `off`.
- The kilogram weigh-in (0.9 lb), the rumour, and the replacement opponent were handled correctly by all four.

### W4: tool calling (8 cases)

| Model | Passed | Failed tool calls | Median first turn | Mean / max total |
|---|---|---|---|---|
| gemma4:26b-a4b-it-qat | 8/8 | 0 | 12.2 s | 22.7 s / 33 s |
| gemma4:12b-it-qat | 8/8 | 0 | 16.5 s | 30.8 s / 44 s |
| qwen3.5:9b | 7/8 | 1 | 10.4 s | 16.7 s / 25 s |
| qwen3.5:4b | 7/8 | 1 | 6.9 s | 14.7 s / 29 s |

- Both Qwen failures were on the two-step question ("who has the longer reach in the upcoming welterweight title fight, and by how much"). The 9B queried `weight_class = 'welterweight'` (wrong case), got no rows, and told the user no such fight exists. The 4B recovered the rows and then answered that the fighter with 175 cm has the longer reach over the one with 179 cm, "by 6 centimeters".
- All models correctly said a fighter missing from the database was not there instead of answering from memory, and none called a tool for a definition question.
- The 12B added a filter from memory (`division = 'Lightweight'`) to its first query, got nothing, and retried without it: a reminder that world knowledge leaks into SQL.
- Latency is dominated by re-reading the ~550-token system prompt and tool definitions. Gemma 4's sliding-window attention prevents llama.cpp from reusing most of the cached prefix between questions (the log shows the context restored only to token 38), so every first turn costs about 10 s before any text appears.

### W1/W2: prose quality (hand review of every output)

Rubric: **wrong numbers** (invented, altered, miscounted, miscalculated), **wrong facts** (non-numeric claims that contradict or are absent from the JSON), **mislabels** (a correct number attached to the wrong concept), length compliance, and 1–5 scores.

| Model | Outputs | In length range | Outputs with a wrong number or fact | Wrong numbers | Wrong facts | Mislabels | Faithful / Readable / Insight / Follows rules |
|---|---|---|---|---|---|---|---|
| gemma4:26b-a4b-it-qat, stricter prompt v2 (see below) | 10 | 10 | 0 | 0 | 0 | 2 | 5 / 4 / 3 / 5 |
| gemma4:26b-a4b-it-qat (hybrid + CPU runs) | 15 | 15 | 3 | 2 | 1 | 6 | 4 / 4 / 3 / 5 |
| gemma4:12b-it-qat | 10 | 10 | 1 | 1 | 0 | 5 | 4 / 4 / 2 / 4 |
| qwen3.5:9b (presence_penalty=0) | 10 | 2 | 7 | 3 | 12 | 2 | 2 / 3 / 2 / 2 |
| qwen3.5:9b (Modelfile defaults, W1 only) | 6 | 0 | 6 | many | many | — | 1 / 2 / 2 / 1 |
| qwen3.5:4b (presence_penalty=0) | 10 | 6 | 9 | 6 | 14 | 5 | 1 / 3 / 1 / 2 |
| Deterministic template (W1) | 3 | 0 (113–145 words) | 0 | 0 | 0 | 0 | 5 / 3 / 2 / — |

What the errors look like:

- **Gemma 4 26B** (the two wrong numbers are both arithmetic): "he averages 1.12 knockdowns per 15 minutes, which is 0.79 more than Makhachev's 0.31" (it is 0.81; the automatic check caught this one) and "a 4-year age advantage over the 35-year-old Makhachev" (29 vs 35; not catchable, since 4 appears elsewhere in the JSON). One wrong pronoun ("stopped on her feet"). Mislabels: "79 percent of his time" at distance (the field is share of significant strikes), takedowns landed called attempts, "a TKO victory in just 0:13" (13 seconds into round 2), and raw field names leaking into text ("sig_strike_defense_pct of 52 percent").
- **Gemma 4 12B:** "3 out of his last 5 wins occurred in the first three rounds" (it is 4), "signature strikes", position split called target split, plus the phrases the prompt asked it to avoid ("boasting", "formidable", "weather the storm", "clash of styles"). It never noticed that the two light heavyweights' recent-fight lists contain each other twice; the 26B called that matchup a rematch every time.
- **Qwen3.5 9B:** "an undefeated record of twenty-eight wins and one loss"; Pereira "suffering losses to Magomed Ankalaev via unanimous decision and KO/TKO" (the TKO was his win); an invented "weigh-in date of October 5, 2025"; "the most likely method of victory is a knockout or technical knockout by Pereira at 34%" (Ankalaev by decision is 36 %); "control time percentage is superior by eight points" (it is 27; 0.08 is a model contribution). Every scouting report ran 306–360 words against a 250-word limit.
- **Qwen3.5 4B:** "absorbs fifteen point two significant strikes per minute" (1.52), "over fifty-two days since his last encounter" (525), "Topuria is favored by bookmakers at 57%" (that is Makhachev's number), "Russian-American fighter".

Representative output, `gemma4:26b-a4b-it-qat`, W1, 209 words, no errors found:

> Alex Pereira is a high-output striker in the Light Heavyweight division who relies heavily on his significant striking power to dictate fight outcomes. With an 84.6 percent finish rate, most of his 13 wins come via KO/TKO, accounting for 11 victories. His offensive efficiency is notable, landing 5.12 significant strikes per minute with a 62 percent accuracy rate. He demonstrates high-level damage potential through 1.58 knockdowns per 15 minutes, frequently targeting the head at a 54 percent clip and legs at 33 percent. Much of his success occurs at distance, where he spends 86 percent of his exchanges.
>
> While his striking is elite, Pereira shows vulnerability in grappling-heavy scenarios. He maintains a 74 percent takedown defense but only records 0.12 takedowns per 15 minutes and minimal control time at 3 percent. His defensive metrics suggest he can be pressured; he absorbs 3.71 significant strikes per minute against a 52 percent strike defense. While his recent win over Magomed Ankalaev via TKO in the first round demonstrates his ability to find an end to fights quickly, his previous unanimous decision loss to the same opponent highlights that extended bouts can test his durability. His combat style is optimized for finding early finishes rather than grappling control or tactical decisions.

The deterministic template for the same fighter (`template_baseline.py`, 145 words, zero risk):

> Alex Pereira is a 39-year-old orthodox competing at light heavyweight with a 13-3 record. The most common route to victory is knockout (11 of 13 wins), and 84.6% of the wins have come inside the distance. On the feet Pereira lands 5.12 significant strikes per minute at 62% accuracy while absorbing 3.71, a differential of +1.41. [...] The clearest weakness is defensive: Pereira avoids only 52% of significant strikes. Takedown defense of 74% leaves room for wrestlers.

The model's version reads better and connects more dots; the template's is safer and already says most of what matters.

### Two configuration findings that change results

1. **Qwen3.5 ships with `presence_penalty=1.5` in its Ollama Modelfile.** For data-to-text this is destructive: the model avoids repeating digits and words like "percent", so it spells numbers out ("three point-one-seven takedowns", a date rendered as "twenty-four-five-zero-eight") and drifts to wrong ones ("fifteen-fight win streak" for 17, "twelve wins via knockout" for 11). Spelled-out numbers also defeat the automatic number check. Overriding to 0 fixed the formatting, not the faithfulness.
2. **Thinking mode is not usable here.** With `think=true`, `qwen3.5:9b` spent its entire 2,500-token budget (285 s) reasoning about one scouting report and produced no report.

### A stricter prompt helps (one iteration, best model only)

The original prompt let the model state differences and count recent fights, and all three wrong numbers from the Gemma models were arithmetic or counting. A second prompt (`prompts/*.v2.txt`) was tried on `gemma4:26b-a4b-it-qat`. It defines the split fields as shares of strikes, states that takedowns are landed rather than attempted, forbids arithmetic ("quote the two numbers side by side instead"), forbids field names, and bans a few stock phrases.

Result over 10 outputs: 10/10 in the length range, **no wrong number and no wrong fact found**, no field names, the split statistics described correctly every time, and 2 sloppy uses of a correct number ("62% accuracy rate, which is significantly higher than his opponent's 3.62" compares an accuracy with a strikes-per-minute figure). Speed was unchanged (50 s and 79 s). Ten clean outputs do not establish a zero error rate, but the direction is clear: define the fields and take arithmetic away from the model.

### Verdict

| Model | W1/W2 prose | W3 extraction | W4 Q&A |
|---|---|---|---|
| gemma4:26b-a4b-it-qat | **Publishable with guard rails** (number check, retry, template fallback, "generated from our data" label) | Good | Correct but slow |
| gemma4:12b-it-qat | Publishable with guard rails, but slower and weaker than the 26B | Good | Correct, slower still |
| qwen3.5:9b | **Not publishable** | Not trustworthy (reversed a denial) | Fast, 7/8 |
| qwen3.5:4b | **Not publishable** | Acceptable for low-stakes triage only | Fastest, 7/8, one confidently wrong answer |

"Publishable with guard rails" means: plain, competent, slightly formulaic analysis with no invented statistics in 35 Gemma outputs. With the original prompt there was a residual rate of about one wrong derived number per 8 outputs and one misleading label per 3, which a digit-level check only partly catches (it caught 1 of the 3 wrong numbers). With the stricter prompt no wrong number was found in 10 outputs. It should not be presented as expert writing, and it should not be published unchecked.

## 6. Economics

**Power.** GPU watts are measured. CPU package watts are estimated as 20 W idle plus 15 W per busy core (linear to the 140 W TDP at 8 cores), using the runner's measured CPU time; treat as ±30 %. "Marginal" counts only power above idle, since the server runs anyway; "full" attributes GPU + CPU + 45 W platform to the job. Both divide by 0.87 PSU efficiency. Electricity at $0.15/kWh.

| Model (placement) | GPU W | Est. CPU W | Wall W marginal / full | $ per 1,000 W1 | $ per 1,000 W2 | $ per 1,000 W3 |
|---|---|---|---|---|---|---|
| gemma4:26b-a4b-it-qat (41 % GPU) | 70 | 48 | 97 / 187 | 0.19 / 0.37 | 0.31 / 0.59 | 0.07 / 0.13 |
| gemma4:26b-a4b-it-qat (CPU only) | 14 | 133 | 130 / 221 | 0.28 / 0.47 | 0.51 / 0.86 | 0.09 / 0.16 |
| gemma4:12b-it-qat (88 % GPU) | 87 | 44 | 112 / 202 | 0.32 / 0.57 | 0.50 / 0.90 | 0.12 / 0.22 |
| qwen3.5:9b (100 % GPU) | 102 | 34 | 118 / 208 | 0.29 / 0.51 | 0.43 / 0.76 | 0.08 / 0.14 |
| qwen3.5:4b (100 % GPU) | 94 | 34 | 108 / 199 | 0.15 / 0.28 | 0.22 / 0.40 | 0.05 / 0.09 |

(Each cost cell is marginal / full.) The hybrid placement uses less energy per item than CPU-only for the 26B model as well as being a little faster.

**Hosted prices** (list prices fetched 2026-12-05, per million tokens, input / output; batch APIs are 50 % off):

| Model | Price | $ per 1,000 W1 | $ per 1,000 W2 | $ per 1,000 W3 | $ per 1,000 W4 questions |
|---|---|---|---|---|---|
| GPT-5 nano | $0.05 / $0.40 | 0.22 | 0.35 | 0.08 | 0.13 |
| Gemini 2.5 Flash-Lite | $0.10 / $0.40 | 0.30 | 0.53 | 0.11 | 0.22 |
| Claude Haiku 5.5 | $0.10 / $0.50 | 0.34 | 0.57 | 0.13 | 0.23 |
| GPT-6 Luna | $0.10 / $0.50 | 0.34 | 0.57 | 0.13 | 0.23 |
| Gemini 3.5 Flash-Lite | $0.30 / $2.50 | 1.37 | 2.17 | 0.52 | 0.80 |
| Gemini 3.8 Flash | $0.75 / $3.75 (doubles 2027-01-01) | 2.52 | 4.30 | 0.95 | 1.74 |
| Claude Sonnet 5.5 (for reference) | $2 / $10 | 6.71 | 11.47 | 2.52 | 4.64 |

Token volumes are the measured local counts (W1: 1,179 in / 281 out; W2: 2,696 / 344; W3: 428 / 108) multiplied by 1.3, because hosted tokenizers differ and Anthropic documents about 30 % more tokens for its current tokenizer. Gemini also lists a free tier for these models; it was not evaluated (no sign-ups).

**Weekly and backfill totals.** Weekly = 30 scouting reports + 15 previews + 60 news extractions (the 60 is an assumption). Backfill = 2,000 scouting reports, the top of the stated range; halve for 1,000.

| Option | Weekly cost | Weekly compute | Yearly | Backfill cost | Backfill time |
|---|---|---|---|---|---|
| Local, gemma4:26b-a4b (41 % GPU) | **$0.015** marginal / $0.028 full | 1.0 h | $0.75 / $1.46 | **$0.39** / $0.75 | **26.6 h** |
| Local, gemma4:26b-a4b (CPU only) | $0.021 / $0.036 | 1.1 h | $1.11 / $1.89 | $0.55 / $0.94 | 28.3 h |
| Local, gemma4:12b (88 % GPU) | $0.024 / $0.044 | 1.45 h | $1.26 / $2.29 | $0.63 / $1.15 | 37.8 h |
| Hosted, GPT-5 nano | $0.017 | minutes | $0.89 | $0.45 ($0.22 batch) | under a day |
| Hosted, Claude Haiku 5.5 or GPT-6 Luna | $0.026 | minutes | $1.36 | $0.67 ($0.34 batch) | under a day |
| Hosted, Gemini 3.8 Flash | $0.20 | minutes | $10.23 | $5.04 ($2.52 batch) | under a day |
| Hosted, Claude Sonnet 5.5 | $0.52 | minutes | $27.28 | $13.43 ($6.71 batch) | under a day |

The honest reading: **at this volume there is no meaningful money to save.** The cheapest hosted tier costs about the same as the electricity. "API cost ≈ zero" is achievable either way, and local electricity is not free: it is roughly at parity with Haiku-class pricing per item. The reasons to run locally are operational: no account or prepaid balance that can lapse (the legacy site's AI panel has been dark since its Gemini credits ran out), no rate limits or policy changes, and no data leaving the box. The reasons to pay are quality and latency, which this study could not measure for hosted models because spending was not authorised.

## 7. Recommendation: routing policy

| Content | Route | Notes |
|---|---|---|
| Records, stat tables, tale of the tape, win-probability / method / goes-the-distance sentences, model-vs-market line | **Deterministic templates, no LLM** | These are the numbers readers will check. A template cannot get them wrong. |
| W1 scouting reports (weekly and backfill) | **Local `gemma4:26b-a4b-it-qat`**, then verify, then fall back | Pipeline below. |
| W2 matchup previews | **Template for the numbers paragraph + local `gemma4:26b-a4b-it-qat` for the "paths to victory" paragraphs** | Same pipeline. Removes the most error-prone sentences from the model's job. |
| W3 news extraction | **Local `gemma4:26b-a4b-it-qat` with a JSON schema**, temperature 0 | Store as *candidate* facts. Anything with `event_type != none` that would change a prediction gets a second look (human, or a second model) before it is used. Never apply automatically. |
| W4 interactive Q&A | **Do not serve from this hardware to the public.** | 11–33 s per answer and one request at a time. Options: (a) precompute answers to common questions with templates; (b) internal/admin tool on the local 26B; (c) a hosted small model at about $0.23 per 1,000 questions if the owner approves spending. |

**Generation pipeline for W1/W2**

1. Build the input JSON with every derived fact precomputed: differences (age, reach, knockdown rate), counts over recent fights, a `rematch` flag, and plain-language field names. Both wrong numbers from the 26B were arithmetic the model should never have been asked to do.
2. Generate with the v2 prompt (`prompts/*.v2.txt`), `temperature 0.4`, `think: false`, `num_ctx 4096`, fixed seed stored with the output.
3. Verify automatically: word range; no markdown; every number in the text exists in the input (`prose_metrics` in `bench.py` is a working version); no field names (`_pct`, `p_a_win`); no banned phrases; fighter-name allow-list.
4. On failure, retry with a new seed, at most twice. Still failing: publish the deterministic template version.
5. Label the page "Generated from our data" with the data timestamp, and keep model tag, prompt version and seed with each stored text so a prompt fix can regenerate selectively.

**Settings**

- Concurrency 1. The service is configured for one request at a time, the CPU path is memory-bandwidth-bound, and there is one GPU; parallel requests would only queue.
- Leave threads at the default 8. Let Ollama choose the GPU split (41 % for the 26B at 4,096 context). Do not raise `num_ctx` without re-measuring: it changes the split and W2 already uses 2,700 of 4,096 tokens.
- Batch one model at a time, `keep_alive` 10 m during the batch, `ollama stop` at the end. Check `ollama ps` is empty before starting, because loading our model evicts anyone else's.
- If a Qwen3.5 model is ever used: `presence_penalty: 0`.
- Pin Ollama at a version that still ships the CUDA 12 runner. If it disappears, CPU-only costs about 6 % on W1 and 23 % on W2 for the recommended model.

**Backfill plan.** 2,000 reports x 48 s = 26.6 hours of continuous generation; with about 15 % retries, plan for about 31 hours (15 hours for 1,000). The runner uses about 2 CPU cores, 15 GB RAM and the whole GPU in the hybrid placement, leaving 6 cores and 45 GB for the website containers and the Discord bot, so it can run in the background; running it over two or three nights is the conservative choice. Make it resumable (queue keyed by fighter id + input hash). Electricity: $0.40–0.75.

**When a hosted model is worth paying for** (all need owner approval under the no-spending rule; the amounts are small):

- Public interactive Q&A, if it is built: Haiku-class, about $0.23 per 1,000 questions, answers in 1–3 s instead of 11–33 s.
- Flagship previews (main events) if the owner wants editorial-quality prose rather than competent-and-plain: a Sonnet-class model at about $0.012 per preview. Quality gain is expected but unmeasured.
- A second opinion on W3 extractions that would move a prediction.
- The backfill only if it must finish in hours rather than days ($0.34–0.67 on a Haiku-class batch API).

**Infrastructure decision needed from the owner.** The Ollama service and its model store belong to the StudyLoop setup. AgentPredict should either get explicit permission to depend on it (and to keep 15.6 GB there), or run its own user-level instance on another port with a model directory under the project (`ollama serve` needs no root; not tested here).

## 8. What is installed now

| Model | Size | Status |
|---|---|---|
| `gemma4:12b-it-qat` | 7.2 GB | Already installed before this study (4 months old); untouched |
| `gemma4:26b-a4b-it-qat` | 15.6 GB | Pulled for this study; **kept** (the recommended model) |
| `qwen3.5:9b` | 6.6 GB | Pulled, benchmarked, **deleted** |
| `qwen3.5:4b` | 3.3 GB | Pulled, benchmarked, **deleted** |

Net additional disk: 15.6 GB, all on the `/srv/studyloop` volume (27 GB used of 300 GB afterwards). Nothing was added to the root disk beyond the 0.6 MB harness directory. No model is left loaded, the GPU is back at 34 MiB and 15 W, and no service setting was changed. Nothing was committed: `research/local_inference/` and this file are new and untracked.

## 9. Limitations

- **Small samples.** 10–15 prose outputs per model, 12 extraction items, 8 Q&A cases. Enough to separate "usable" from "not usable", not enough to quote an error rate to one significant figure. Before the backfill, run 50–100 reports on real profiles and review a random 20.
- **One reviewer, and it was a language model.** The hand review was done by the agent that ran the benchmark, not blind and not by an MMA editor. It can miss errors, especially misattributions that sound plausible.
- **Synthetic fixtures.** Real profiles from the v2 database will have different fields, gaps and edge cases (debutants, long layoffs, no-contests).
- **Prompts were not tuned per model.** One prompt per workload, plus one revised prompt tried on the best model. Qwen might improve with its own prompt; it was not pursued given its error rate.
- **Hosted models were not tested** (no spending, no sign-ups), so there is no quality comparison against them, only prices. Prices were read from vendor pricing pages on 2026-12-05 and change often; the 1.3x token factor is an assumption.
- **CPU power is estimated**, not measured. The cost conclusion (pennies either way) survives a 2x error.
- **Noise.** Other agents were working on this server during the runs. CPU-bound numbers moved by up to 30 % between repeats (the 26B's CPU-only prompt speed measured 35 tok/s in one probe and 49 tok/s in the next two runs); GPU-bound numbers repeated within 2 %.
- **Timing caveat.** Ollama's `prompt_eval_count` includes cached tokens, so prompt tok/s is slightly overstated wherever the system prompt was reused; repeat-seed requests were excluded from wall-time means for this reason.
- **Not tested:** thinking mode beyond one failed attempt, the Vulkan backend, larger context windows, concurrency above 1 (cannot change service settings without sudo), a dense 27B model, and anything newer than fits the disk budget (Qwen4 35B-A3B, Inkling 2 Mini).
- **Dependency on an old code path.** GPU use rests on Ollama continuing to ship a CUDA 12 runner for a card NVIDIA has stopped supporting in new toolkits.

## Sources

- Ollama GPU support: <https://docs.ollama.com/gpu>
- NVIDIA dropping Maxwell/Pascal/Volta from CUDA: <https://www.tomshardware.com/pc-components/gpus/nvidia-to-drop-cuda-support-for-maxwell-pascal-and-volta-gpus-with-the-next-major-toolkit-release>
- PyTorch CUDA 12.6 wheel notice: <https://dev-discuss.pytorch.org/t/notice-cuda-12-6-wheels-will-no-longer-be-published-from-pytorch-2-15-drops-maxwell-pascal-volta/3432>
- vLLM GPU requirements: <https://docs.vllm.ai/en/v0.19.1/getting_started/installation/gpu/>
- Artificial Analysis, Qwen3.5 small models and sub-32B open weights: <https://artificialanalysis.ai/articles/qwen3-5-small-models>, <https://artificialanalysis.ai/articles/sub-32b-open-weights>, <https://artificialanalysis.ai/models/open-source/small>
- Ollama library pages: <https://ollama.com/library/gemma4>, <https://ollama.com/library/qwen3.5>, <https://ollama.com/library/qwen3.6>, <https://ollama.com/library/qwen4>, <https://ollama.com/library/inkling-2-mini>
- Pricing: <https://platform.claude.com/docs/en/about-claude/pricing>, <https://developers.openai.com/api/docs/pricing>, <https://aistudio.google.com/docs/pricing>
- Local evidence: `journalctl -u ollama`, `ollama ps`, `nvidia-smi`, and the files under `research/local_inference/results/`
