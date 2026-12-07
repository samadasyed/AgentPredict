# AgentPredict MMA — agent instructions

You are continuing a long-running, multi-session transformation of
agentpredictmma.com. **Before doing anything else, read `docs/RESUME.md`**
(exact current state and next actions), then skim `docs/MISSION.md` (the
owner's standing brief) if you have not seen it this session. Verify the
documented state against `git status` / `git log` before acting on it.

## What this repo is

Two systems live side by side. **Since 2026-12-06 the public site is v2**;
the legacy code is kept for reference and rollback:

| | Legacy v1 (replaced; containers kept) | v2 platform (live at agentpredictmma.com) |
|---|---|---|
| Code | `agents/ engine/ gateway/ rag/ dashboard/ proto/ scripts/` | `src/agentpredict/`, `tests/`, `research/` |
| What | Real-time Polymarket-odds dashboard: pollers → gRPC → C++ ring buffer → WebSocket → React SPA, plus Gemini/Pinecone "explain the odds move" | Own MMA database, rating system, backtested prediction engine, server-rendered site |
| State | No database; nothing persisted | SQLite at `data/agentpredict.sqlite` + raw snapshots in `data/raw/` |
| Docs | `handoff/`, `agentdocs/`, `humandocs/` (accurate for v1) | `docs/` |

Production = the container `ap-web` (the v2 site) behind the Cloudflare
tunnel `ap-tunnel`, reading the database the timers on this host keep
current. The legacy containers are still there: `ap-dash` stopped, the other
five running and unused. **Never stop, restart, rebuild, or deploy any `ap-*`
container without the owner's explicit approval.** A change to the site
reaches visitors only through `ops/web/build.sh` and then
`ops/web/release.sh --yes-switch-production` (see `ops/README.md`). The
owner gave standing permission for such releases of merged work on
2026-12-06, on condition that he is notified each time of what was released;
everything else that touches the `ap-*` containers still needs his word. Do not run the legacy `scripts/deploy.sh`: it
would start the old dashboard beside the new site. Other projects on this server (`~/AutoGetCracked*`,
`~/StudyLoop`, `/srv/studyloop`) are out of bounds.

## Where knowledge lives (`docs/`)

| File | Contents |
|---|---|
| `RESUME.md` | Current phase, in-flight work, blockers, exact next steps. Update it whenever state changes. |
| `MISSION.md` | The owner's original brief. Do not edit. |
| `DECISIONS.md` | Architecture decisions with rationale and rejected alternatives. |
| `ROADMAP.md` | Prioritized work. |
| `PROGRESS.md` | What has shipped, with measurements. |
| `EXPERIMENTS.md` | Modeling experiments: method, results, including failures. |
| `BENCHMARKS.md` | Baselines and before/after numbers. |
| `DATA_SOURCES.md` | Source comparison, licensing, ingestion notes. |
| `COSTS.md` | Current and proposed costs, funding requests. |
| `PRODUCT.md` | Positioning, competitors, business opportunities. |
| `research/` | Full reports from research agents (the source material for the files above). |

## Working rules

- **Commit small and often** on branch `samad` (the owner's working branch;
  PRs go `samad` → `main`). Conventional prefixes (`feat:`, `fix:`, `test:`,
  `docs:`, `refactor:`, `perf:`, `build:`, `chore:`), one logical change per
  commit, tree left working. Never force-push, never rewrite pushed history.
- **Secrets**: `.env` is gitignored. Never print, log, or commit key values.
- **No spending**: no paid APIs, subscriptions, or upgrades without approval.
  Log requests in `docs/COSTS.md`.
- **Network etiquette**: all scraping goes through `agentpredict.fetch.Fetcher`
  (robots.txt, rate limit, cache, provenance). Do not write ad-hoc
  `requests.get` loops against source sites.
- **Evidence over intuition**: modeling claims need a chronological backtest
  recorded in `docs/EXPERIMENTS.md`; keep unfavourable results.
- **The ledger is permanent**: `forecasts` rows are never edited or deleted,
  and the database holding them is never rebuilt from scratch. A refresh
  timer appends to it hourly, and a second timer commits and pushes new
  lines of `ledger/checkpoints.jsonl` twice a day (`ops/publish.sh`): keep
  the working copy on `samad` so it can.
- **No leakage**: any feature for a fight may use only information available
  before that fight's date. Scraped "career averages" are as-of-today and must
  never be used as historical features — recompute from per-fight stats.

## Commands

```bash
uv sync --extra model --extra web      # install (host python 3.14, uv-managed venv in .venv)
uv run pytest -q                       # v2 test suite
uv run ruff check src tests            # lint
uv run ruff format src tests           # format
uv run ap --help                       # v2 operations: sync-schedule/-stats/-markets/-prices, rate, forecast, analyze, grade, verify-ledger, backup, serve
ops/refresh.sh                         # one full unattended pass (also runs hourly; see ops/README.md)
make test-py                           # legacy v1 Python suites (needs .venv-test; see handoff/RUNBOOK.md)
.venv-test/bin/python scripts/shoot.py <url> <out.png> <wait_s> [--mobile] [--full] [--dark]   # screenshots (host chromium-browser)
```

## Environment facts worth knowing

- Fedora 43, i7-5960X (8C/16T, AVX2), 62 GB RAM, Quadro M4000 8 GB, no sudo.
- Host has Python 3.14 + `uv`, `chromium-browser`, rootless podman, Ollama on
  `127.0.0.1:11434`. No node on the host (use a `node:20-slim` container).
- `podman logs --tail` on `ap-pm` is very slow (huge journald log); use
  `--since 10m`.
