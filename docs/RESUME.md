# RESUME — exact current state

> Update this file whenever state changes. A new session should be able to act
> from this page alone, after checking it against `git status` and `git log`.

## Current objective

Transform agentpredictmma.com from a real-time odds relay into "the public
scoreboard for UFC forecasting" (`docs/PRODUCT.md`): own database → ratings and
a backtested model → frozen, hash-chained forecasts beside market prices →
server-rendered site that grades everyone after each card.

**UFC 335 (2026-12-12) is the first card that will be graded.** Model
forecasts for every open bout and firm market prices are in the ledger, a
timer keeps them current until the 12:00 UTC lock, and the ledger heads in
`ledger/checkpoints.jsonl` are public on GitHub. New lines in that file
become public only when they are committed **and pushed**: a timer on this
machine does that twice a day, the first time four minutes before the lock
(`ops/publish.sh`, see `ops/README.md`).

## Running on this machine (v2: this is production since 2026-12-06)

| What | How to see it | How to stop it |
|---|---|---|
| Refresh timer: hourly at :07 and at 11:50 UTC | `systemctl --user list-timers 'agentpredict-*'`; `journalctl --user -u agentpredict-refresh.service -n 30` | `ops/uninstall-timer.sh` (removes both) |
| Price timer: every ten minutes, acts only from the day before a card to the day after | `journalctl --user -u agentpredict-prices.service -n 30` | same |
| Publish timer: 11:56 and 23:56 UTC. Commits new checkpoint lines, pushes `samad`, merges into `main` when nothing else differs | `journalctl --user -u agentpredict-publish.service -n 30`; `systemctl --user --failed` | same |

Each pass (`ops/refresh.sh`, about ten seconds, a few minutes when notes
are written) verifies the ledger, syncs the schedule, statistics and prices,
rebuilds ratings, issues forecasts, appends a checkpoint line when the ledger
grew, writes up to three AI notes with the local model, stores report cards
for finished cards, and takes one verified snapshot a day into
`data/backups/` (14 kept). It never commits or pushes; the publish timer
does, for the checkpoint file only. Details and restore steps:
`ops/README.md`.

**Session routine:** check the refresh journal for `FAILED` and
`systemctl --user --failed` for a publish run that could not push. Leave
`ledger/checkpoints.jsonl` to the publish timer (committing it by hand is
harmless, just unnecessary). The timer pushes whatever is committed on
`samad`, and it merges into `main` by itself only while the checkpoint file
is the sole difference: open and merge the pull request for any other work
as before. Keep the working copy on `samad`; on another branch the timer
skips its turn.

The public site is the container `ap-web` (image
`localhost/agentpredict-web:live`; `podman ps` shows the build it runs), also
reachable on this machine at `127.0.0.1:8610`. It reads the same database
the timers write, so data changes show up by themselves; **code and wording
changes do not until a release** (`ops/web/build.sh`, then
`ops/web/release.sh --yes-switch-production`; allowed for merged work,
and the owner must be notified of what was released).
For development, `ap serve` starts a copy of the working tree on
127.0.0.1:8600; none is left running.

## What exists on branch `samad` (485 tests green, ruff clean)

| Area | Module | State |
|---|---|---|
| DB + migrations 0001–0014 | `agentpredict.db` | done |
| Raw store + polite fetcher | `rawstore`, `fetch` | done |
| Loader with multi-source linking, ownership, discrepancy queue | `ingest.load` | done |
| Name identity (exact / reordered / subset / fuzzy tiers) | `ingest.identity` | done |
| Historical bootstrap (UFCStats-layout CSVs) | `ingest.ufcstats_csv`, `ap ingest-csv` | done |
| Schedule + results from Wikipedia | `ingest.wikipedia`, `ingest.schedule_sync`, `ap sync-schedule` | done; runs hourly |
| Statistics and measurements for new bouts (mirror, D-014) | `ingest.fightcanon`, `ingest.stats_sync`, `ap sync-stats` | done; runs hourly; reports bouts still waiting. Booked newcomers are found through the mirror's name search (`newcomers_found`, `newcomers_waiting` in the report) |
| Polymarket archive | `markets.*`, `ap sync-markets` | done; runs hourly |
| Market price series for charts (D-015) | `markets.history`, `ap sync-prices` | done; hourly, and every ten minutes around a card |
| Ratings (Elo, Glicko-style), stored per bout | `ratings`, `ap rate` | done; runs hourly |
| Features, models, walk-forward backtest vs the closing line | `modeling`, `ap load-odds` / `backtest` / `train` | done; audited for leakage (clean); numbers in `BENCHMARKS.md` |
| Forecast ledger (append-only, hash chain) | `ledger` | done |
| Forecast job | `forecasting`, `ap forecast [--dry-run] [--checkpoint FILE]` | done: model + firm market sources, re-issue on a move of 0.01, lock at 12:00 UTC |
| Ledger check and backups | `backup`, `ap verify-ledger`, `ap backup` | done |
| Unattended refresh | `ops/` | done; timer enabled |
| CI | `.github/workflows/ci.yml`, `ops/check-checkpoints.sh` | runs on push |
| Website | `agentpredict.web`, `ap serve` | see below |
| Grading | `grading`, `ap grade`, `web.reportcard` | report card per finished card, stored append-only with revisions (`report_cards`); page at `/events/<slug>/report`; scoreboard totals are still computed from the ledger on read |
| AI analysis notes (D-015) | `analysis` (`basis`, `facts`, `check`, `prompts`, `ollama`, `job`, `notes`), `ap analyze [--limit N]`, `web.analysis` | done; runs in every pass. A preview per fight on the next card and a note when a trusted price moves 4 points in a day; the local model writes from a fact sheet, code checks every number, a template is the fallback. Table `analyses` is append-only. Changing `prompts.py` or `facts.sheet` needs `PROMPT_VERSION` bumped; stored notes are not rewritten by a bump |
| Local language-model benchmark | `research/local_inference/` | done; routing in D-012 |

Dev database `data/agentpredict.sqlite` (gitignored): 2,802 fighters, 808
events, 9,027 completed + 49 scheduled fights, per-round statistics kept
current by `ap sync-stats`, 10 Polymarket markets, 6,922 historical moneylines, rating tables,
47,371 backtest forecasts, and the ledger. **The ledger lives only in this
file and its snapshots: never rebuild over it.** To rebuild everything else on
an empty database:
`ap migrate && ap ingest-csv data/external/greco1899_scrape_ufc_stats && ap sync-schedule --page "UFC_Fight_Night:_Adesanya_vs._Kopylov" && ap sync-schedule && ap sync-markets && ap load-odds data/external/kaggle_mdabbert_ultimate_ufc/ufc-master.csv && ap rate && ap backtest && ap train`.
Older hand-made copies: `data/scratch/pre_sync.sqlite`,
`data/scratch/pre_model.sqlite` (no ledger). The trained model is
`data/models/logistic-v1_2026-12-05.json`; it is not refitted automatically
(D-013).

Next free migration number: 0015.

## Website (`src/agentpredict/web/`)

FastAPI + Jinja2, no build step, no client framework. Pages: `/` (next card
with forecast bars beside the market), `/events`, `/events/<slug>`,
`/events/<slug>/<a>-vs-<b>` (one canonical order, the other redirects),
`/events/<slug>/report` (stored report card), `/fighters` (index by family
name), `/fighters/<slug>`, `/rankings/<division>`, `/scoreboard`, `/methodology`,
`/about`, `/search`, `/ledger.jsonl` (the whole ledger; `static/verify_ledger.py`
re-hashes it with the standard library alone), `/feed.xml`, `/calendar.ics`,
plus `robots.txt`,
`sitemap.xml`, `healthz`. Charts are
server-generated SVG. CSP is `default-src 'self'`; no inline scripts or styles.

- Forecast shown for a bout, in order of preference: the latest ledger entry
  per forecaster issued before the lock → the live Polymarket view → a number
  from the two ratings alone, labelled "Ratings only" and never graded.
- Ratings come from `fighter_current_rating` / `fighter_rating_history`
  (`web/ratings.py`); a booked fighter is listed in the division of the next
  bout.
- The bout page shows the model's factor groups from the ledger entry's
  `detail_json`.
- `/methodology` computes the test record and calibration from
  `backtest_forecasts` and states that the model loses to the market.

Screenshots: `docs/screenshots/before/` (legacy) and `after/`.

- Bout pages draw the market's price over time with the model's forecast on
  the same axis (`charts.price_chart`); card tables carry a seven-day
  sparkline. Pages about upcoming fights re-fetch themselves every minute
  (`static/site.js`, `data-live` on `<main>`).
- For three days after a card the home page leads with its report card,
  then the next card leads again.
- The typeface (IBM Plex Sans, Open Font License) is served from
  `static/fonts/`; nothing loads from another host.
- Bout pages show the AI notes between the odds trend and the tale of the
  tape, each with the facts it was written from; the home page lists the
  latest five.
- **Wording.** The owner asked for plain language everywhere (2026-12-06).
  What a visitor reads says fight (not bout), pick or prediction (not
  forecast), locked in (not frozen), scored (not graded), the record and
  fingerprint (not ledger and hash), US spelling. The model is the
  "In-House AI Model" (`queries.MODEL_NAME`); the method page still says it
  is a logistic regression. Code, tables and these docs keep the old terms.
  The light and dark switch is an icon button in the header.

Still to do on the site (order in `ROADMAP.md`): dark-theme check of the
events, ratings, scoreboard and search pages (`scripts/shoot.py --dark`); a
pass with a screen reader; supporter-tier "notify me" box (`PRODUCT.md`,
not built).

## Background agents

None running. Finished and merged: modeling (35 commits), local-inference
benchmark (13 commits), leakage audit (report folded into `BENCHMARKS.md`),
AI analysis (15 commits).
The modeling agent's worktree `.claude/worktrees/agent-a31caa2a393807303` and
its branch can be removed.

## Next steps (in order)

1. **UFC 335:** the publish timer pushes the checkpoint lines, the last
   time at 11:56 UTC on the day; check on the day that it did. The
   morning after the card, open `/events/ufc-335-oliveira-vs-lopes/report`
   (`ap serve`) and check it against the results and the scoreboard: this
   is the first real report card, built so far only on made-up results.
2. Production: switched to v2 on 2026-12-06 13:47 local (19:47 UTC) with
   the owner's approval. Watch the first days: `podman logs --since 1h
   ap-web`, the refresh journal, and the public `/healthz`.
   **On or after 2026-12-10, if v2 has been healthy:**
   `ops/web/retire-legacy.sh --yes-switch-production` (the owner said yes
   to stopping the idle legacy containers after a few quiet days), then
   notify him. Open: an off-machine backup (he asked how big it is: about
   4 MB a copy compressed; waiting for where it should go) and alerts.
3. What is left of roadmap 7.
4. Modeling follow-ups (roadmap 11–14). Debutants' measurements are in
   (2026-12-07). Next: store their pre-UFC records from the same files
   (migration 0015), then test whether a record helps the model.

## Git

- `samad` is pushed and merged into `main` through a pull request with a
  merge commit, which is how this repository has always merged. Keep that
  flow: commit on `samad`, push, pull request, merge. The owner approved
  pushing and merging this work; ask again before a production deploy.
- Never force-push.
- The repository is **public**. Two things are deliberately not in it and
  live in `data/private/` (gitignored): the security findings of the legacy
  system audit, and one personal section of the owner's brief. Do not
  publish either without the owner asking.
- CI (`.github/workflows/ci.yml`) runs on every push: check its result
  after pushing.

## Legacy v1 — replaced, kept for rollback

`ap-dash` (the old dashboard) is stopped with its restart policy set to
`no`; `ops/web/rollback.sh --yes-switch-production` would bring it back.
`ap-engine`, `ap-rag`, `ap-gateway`, `ap-pm` and `ap-mma` still run and serve
nobody. Its faults are in `docs/research/system-audit.md`; it is not being
patched.

## Pending approvals (ask the owner; do not act without a yes)

1. (Done: pushed and merged.)
2. (Done 2026-12-06: the owner said "Switch it". Same day: releases of
   merged work may be made without asking if he is notified of what was
   released; the idle legacy containers may be stopped after a few quiet
   days.)
3. (Decided 2026-12-06: third-party mirror, D-014. Look at the licensing
   again before the site charges anyone.)
4. Let Gemini / Pinecone / BallDontLie lapse (v2 uses none of them); check the
   Pinecone plan is not billing (`COSTS.md`).
5. Polymarket price redisplay: fine for a free site by common practice; get
   written confirmation before monetising.
6. (Decided 2026-12-06: `gemma4:26b-a4b-it-qat` may stay in the shared Ollama
   store, and the refresh timer stays on.)
7. Supporter tier: nothing is built; a waitlist box is the proposed first step.
8. Any spending (none required so far; ranked options in `COSTS.md`).
