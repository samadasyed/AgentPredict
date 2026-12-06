# RESUME — exact current state

> Update this file whenever state changes. A new session should be able to act
> from this page alone, after checking it against `git status` and `git log`.

## Current objective

Transform agentpredictmma.com from a real-time odds relay into "the public
scoreboard for UFC forecasting" (`docs/PRODUCT.md`): own database → ratings and
a backtested model → frozen, hash-chained forecasts beside market prices →
server-rendered site that grades everyone after each card.

**Time-critical:** get frozen forecasts for **UFC 335 (2026-12-12)** into the
ledger before the 12:00 UTC lock that day. What is missing: the model merged
into `samad`, and the forecast job.

## What exists on branch `samad` (local only; 232 tests green, ruff clean)

| Area | Module | State |
|---|---|---|
| DB + migrations 0001–0007 | `agentpredict.db` | done |
| Raw store + polite fetcher | `rawstore`, `fetch` | done |
| Loader with multi-source linking, ownership, discrepancy queue | `ingest.load` | done |
| Name identity (exact / reordered / subset / fuzzy tiers) | `ingest.identity` | done |
| Historical bootstrap (UFCStats-layout CSVs) | `ingest.ufcstats_csv`, `ap ingest-csv` | done |
| Schedule + results from Wikipedia | `ingest.wikipedia`, `ingest.schedule_sync`, `ap sync-schedule` | done; live run OK |
| Polymarket archive | `markets.*`, `ap sync-markets` | done; live run OK, all UFC 335 markets matched |
| Forecast ledger (append-only, hash chain) | `ledger` | done; **nothing written yet** |
| Metrics, bootstrap, odds de-vig, Elo | `evaluation`, `odds`, `ratings.elo` | done |
| Website | `agentpredict.web`, `ap serve` | **first version done** (see below) |
| Model, features, backtest vs market | modeling agent's branch | **not merged** (see below) |
| Forecast job | `forecasting`, `ap forecast [--dry-run]` | market source done; **model source to add after the merge**; nothing issued for real yet |
| Grading | `web.queries.graded_forecasts` (read side) | scoreboard reads the ledger; no stored metrics job yet |

Dev database `data/agentpredict.sqlite` (gitignored): 2,802 fighters, 808
events, 9,027 completed + 49 scheduled fights, 10 Polymarket markets with
snapshots. Rebuild from scratch:
`ap migrate && ap ingest-csv data/external/greco1899_scrape_ufc_stats && ap sync-schedule --page "UFC_Fight_Night:_Adesanya_vs._Kopylov" && ap sync-schedule && ap sync-markets`.
A backup from before the first Wikipedia sync is at `data/scratch/pre_sync.sqlite`.

Migration numbers: 0001–0009 main line (0008 is next free), 0010–0019
modeling branch.

## Website (`src/agentpredict/web/`)

FastAPI + Jinja2, no build step, no client framework. `ap serve` binds
127.0.0.1:8600. Pages: `/` (next card with forecast bars beside the market),
`/events`, `/events/<slug>`, `/events/<slug>/<a>-vs-<b>` (one canonical order,
the other redirects), `/fighters/<slug>`, `/rankings/<division>`,
`/scoreboard`, `/methodology`, `/about`, `/search`, plus `robots.txt`,
`sitemap.xml`, `healthz`. Charts are server-generated SVG. CSP is
`default-src 'self'`; there are no inline scripts or styles.

Forecast shown for a bout, in order of preference: the latest ledger entry per
forecaster issued before the lock → the live Polymarket view → the results-only
Elo number, labelled "Rating est." and never graded.

Screenshots: `docs/screenshots/before/` (legacy site) and `after/`.

Still to do on the site:
- Replace `web/ratingbook.py` (in-memory Elo) with the modeling branch's
  `fighter_current_rating` / `fighter_rating_history` tables, and show
  `forecast_matchup`'s factor breakdown on the bout page.
- A fighter's division is taken from their last bout (a fighter moving up
  shows under the old division) — prefer the scheduled bout's division.
- Fighter index page, ledger CSV download, Atom feed, ICS calendar.
- Calibration chart has only been exercised with test data.
- The font stack names IBM Plex Sans but does not ship it; self-host (OFL) or
  drop it.
- Dark theme and the event page have not been screenshot-reviewed.

## Background agents

1. **Modeling agent** — git worktree
   `.claude/worktrees/agent-a31caa2a393807303`, branch
   `worktree-agent-a31caa2a393807303`. So far: historical moneylines
   (migration 0010, `ap load-odds`), Glicko, leak-free symmetric features,
   logistic / boosted / blend models, walk-forward backtest, rating tables,
   deterministic training artifacts, `modeling.production.forecast_matchup`,
   `ap rate` / `ap backtest` / `ap train`. Still writing a method-of-victory
   model and its docs when this page was written.
   **To integrate:** bring its own commits across with `git cherry-pick`
   (everything from "feat(db): add historical_moneylines table…" onward on
   that branch), not a merge. Expect conflicts in `ingest/identity.py` and
   `cli.py`; keep the main-line identity logic and add its commands beside
   `serve`. Then run the full suite, apply migrations 0010+ to the dev
   database, and record the backtest honestly in `EXPERIMENTS.md` /
   `BENCHMARKS.md`.
2. **Local-inference agent** — writing `docs/research/local-inference.md` and
   `research/local_inference/` (untracked; review and commit when it reports).

If an agent's output is missing after a restart, it was interrupted: check its
worktree's `git log`, keep what is committed, and redo the rest.

## Next steps (in order)

1. **Integrate the model** (above).
2. **Forecast job**: `ap forecast` already issues `market/polymarket` when
   the quote is firm and under six hours old, and re-issues only on a move of
   0.01 or more. Add a model source that calls `forecast_matchup` and names
   itself `model/<artifact>`; then run `ap sync-markets && ap forecast` for
   real, call `forecasting.checkpoint`, and publish the head (a committed
   checkpoint file; OpenTimestamps if free and simple). **Run before UFC 335.**
   Ledger timestamps are always the real time of issue.
3. **Grading job**: after results sync, compute per-forecaster metrics; the
   scoreboard page already reads graded forecasts from the ledger.
4. Ops packaging for v2: systemd user timers for the two sync jobs and the
   forecast job, SQLite + ledger backup, health monitoring, CI workflow.
   **No deploy without approval.**
5. Docs still to write: `ROADMAP.md`, `PROGRESS.md`, `BENCHMARKS.md`, `MODEL.md`.
6. Later: Polymarket 1-minute history backfill (retention is not guaranteed),
   Wikipedia fighter record tables (pre-UFC records), Wikidata crosswalk,
   template or local-LLM previews, open-data export.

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
3. Statistics for new fights: third-party mirrors vs clean-only (Wikipedia +
   Wikidata) vs paid BALLDONTLIE, which has no per-round figures at any tier
   (`DATA_SOURCES.md`).
4. Let Gemini / Pinecone / BallDontLie lapse (v2 uses none of them); check the
   Pinecone plan is not billing (`COSTS.md`).
5. Polymarket price redisplay: fine for a free site by common practice; get
   written confirmation before monetising.
6. Any spending (none required so far; ranked options in `COSTS.md`).
