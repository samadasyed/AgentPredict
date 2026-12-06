# RESUME — exact current state

> Update this file whenever state changes. A new session should be able to act
> from this page alone, after checking it against `git status` and `git log`.

## Current objective

Transform agentpredictmma.com from a real-time odds relay into "the public
scoreboard for UFC forecasting" (`docs/PRODUCT.md`): own database → ratings and
a backtested model → frozen, hash-chained forecasts beside market prices →
server-rendered site that grades everyone after each card.

**Time-critical:** get frozen forecasts for **UFC 335 (2026-12-12)** into the
ledger before the card. Everything needed except the model and the forecast
job exists.

## What exists (all on branch `samad`, local only, ~103 commits, 214 tests green)

| Area | Module | State |
|---|---|---|
| DB + migrations 0001–0007 | `agentpredict.db` | done |
| Raw store + polite fetcher | `rawstore`, `fetch` | done |
| Loader with multi-source linking, ownership, discrepancy queue | `ingest.load` | done |
| Name identity (exact / reordered / subset / fuzzy tiers) | `ingest.identity` | done |
| Historical bootstrap (Greco UFCStats-layout CSVs) | `ingest.ufcstats_csv`, `ap ingest-csv` | done; 9,013 fights loaded |
| Schedule + results from Wikipedia | `ingest.wikipedia`, `ingest.schedule_sync`, `ap sync-schedule` | done; live run OK |
| Polymarket archive | `markets.polymarket`, `markets.archive`, `markets.quality`, `ap sync-markets` | done; live run OK, 10/10 UFC 335 markets matched |
| Forecast ledger (append-only, hash chain) | `ledger` | done; **nothing written yet** |
| Metrics, bootstrap, odds de-vig, Elo | `evaluation`, `odds`, `ratings.elo` | done |
| Model, features, backtest vs market | modeling agent's worktree | **in progress** (see below) |
| Web app | — | **not started** (next) |

Dev database `data/agentpredict.sqlite` (gitignored): 2,802 fighters, 808
events, 9,027 completed + 49 scheduled fights, 10 markets with snapshots.
Rebuild from scratch: `ap migrate && ap ingest-csv data/external/greco1899_scrape_ufc_stats
&& ap sync-schedule --page "UFC_Fight_Night:_Adesanya_vs._Kopylov" && ap sync-schedule && ap sync-markets`.
A pre-sync backup is at `data/scratch/pre_sync.sqlite`.

Migration number ranges: 0001–0009 main line (0008 next free), 0010–0019
modeling agent.

## Background agents (may still be running; results arrive as notifications)

1. **Modeling agent** — isolated git worktree
   `.claude/worktrees/agent-a31caa2a393807303` (branch
   `worktree-agent-a31caa2a393807303`, forked from `samad` at `10295cc`'s
   parent line). Building: historical moneylines (migration 0010, Kaggle
   mdabbert), Glicko, leak-free features, antisymmetric models, walk-forward
   backtest vs market, `forecast_matchup(...)`, `docs/MODEL.md`,
   `docs/BENCHMARKS.md`, EXPERIMENTS E-002+. **To integrate:** read its final
   report, run its tests, review the diff (`git diff samad...<branch>`), then
   rebase/merge into `samad`. Expect conflicts in `ingest/identity.py` /
   `cli.py` (both sides changed them) — keep main-line identity logic.
2. **Local-inference agent** — writes `docs/research/local-inference.md` and
   `research/local_inference/` (currently untracked; commit when it reports).
3. System audit — **finished**, committed as `docs/research/system-audit.md`.

If an agent's output is missing after a restart, it was interrupted: check the
worktree's `git log`, keep what is committed, and redo the rest.

## Next steps (in order)

1. **Web app** (FastAPI + Jinja2, `src/agentpredict/web/`): design tokens and
   base layout; home (next card with forecast bars), event, bout, fighter,
   rankings, scoreboard/track record, methodology, search; robots.txt,
   sitemap, schema.org. Screenshot with `scripts/shoot.py` at desktop and
   mobile widths into `docs/screenshots/after/`. Bind dev server to 127.0.0.1 only.
2. **Integrate the model** when the agent reports; record results honestly in
   EXPERIMENTS/BENCHMARKS.
3. **Forecast job** (`ap forecast`): for each scheduled bout write
   `model/<version>` and, where `markets.quality` says the quote is firm,
   `market/polymarket` to the ledger; publish the ledger head (git-committed
   checkpoint file; OpenTimestamps if free and simple). Run before 2026-12-12.
4. **Grading job**: after results sync, compute per-forecaster metrics for the
   scoreboard.
5. Ops packaging for v2 (systemd user timers for sync jobs, backup of
   SQLite + ledger, health/monitoring, CI workflow). **No deploy without approval.**
6. Docs still to write: `ROADMAP.md`, `PROGRESS.md`, `DATA_SOURCES.md`,
   `COSTS.md` (distil from `docs/research/*`).
7. Later: Polymarket 1-minute history backfill (retention is not guaranteed),
   Wikipedia fighter record tables (pre-UFC records), Wikidata crosswalk,
   template or local-LLM previews, feeds/ICS, open-data export.

## Decisions made this session that are not yet in DECISIONS.md

- ufcstats.com is behind a JS proof-of-work wall; **we do not bypass it**.
  Schedule/results come from Wikipedia, prices from Polymarket; historical
  per-round stats were bootstrapped from the Greco1899 CSV mirror for
  development only. The ongoing stats-source policy is an owner decision.
- First source to describe an entity owns it; others fill gaps; conflicts go
  to `data_discrepancies`. Stored fighter A/B order is permanent (ledger
  `prob_a` depends on it). Bouts first seen with a result are stored in name
  order so the listing order cannot encode the winner.
- A Polymarket quote counts as a market forecast only if spread ≤ 0.04 and
  volume ≥ $1,000 (`markets.quality`).

## Git

- Branch `samad`; **nothing pushed**. `origin/main` == `origin/samad` (old).
- Never force-push.

## Production (legacy v1) — untouched

Containers `ap-*` keep running. Known faults (details in
`docs/research/system-audit.md`): Gemini credits exhausted since 2026-10-04
(AI panel dead, `/health` green), gRPC reconnect loop, BallDontLie paid tier
lapsed (live stats 401), stale card on the home page, no monitoring, 78%
availability over the retained logs. Not being patched; v2 replaces it.

## Pending approvals (ask the owner; do not act without a yes)

1. Push `samad` and open a PR to `main`.
2. Production cutover v1 → v2 when v2 is ready.
3. Stats-source policy: third-party mirrors of ufcstats data vs clean-only
   (Wikipedia + Wikidata) vs paid BALLDONTLIE ($9.99–39.99/mo).
4. Let Gemini / Pinecone / BallDontLie lapse (v2 uses none of them).
5. Polymarket price redisplay: fine for a free site by common practice; get
   written confirmation before monetising.
6. Any spending (none required so far).
