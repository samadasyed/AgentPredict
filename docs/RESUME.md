# RESUME — exact current state

> Update this file whenever state changes. A new session should be able to act
> from this page alone, after checking it against `git status` and `git log`.

## Current objective

Transform agentpredictmma.com from a real-time odds relay into an MMA
intelligence platform: own database → ratings + backtested prediction engine →
server-rendered site with a public, timestamped track record. See
`docs/MISSION.md`; decisions so far in `docs/DECISIONS.md`.

## Phase

**Phase 1 — foundations and research (in progress).**

Done:
- Full investigation of the legacy system, server, git/GitHub state.
- "Before" screenshots (`docs/screenshots/before/`).
- v2 scaffold: `pyproject.toml` (uv), `src/agentpredict/` with `config`,
  `db` (migration runner), `rawstore`, `fetch` (polite cached fetcher); 17 tests.

In flight (research agents, each writes one report into `docs/research/`):
- `data-sources-fight-data.md` — fight/fighter/event data sources + PoC
- `data-sources-odds-schedule-news.md` — odds, schedule, news sources + PoC
- `competitors-and-product.md` — competitive landscape, SEO, design principles
- `local-inference.md` — Ollama / Quadro M4000 benchmark (`research/local_inference/`)
- `system-audit.md` — legacy baseline metrics, cost audit, bug/security audit
- `modeling-prior-art.md` — MMA prediction literature and experimental plan

If a report is missing or truncated when you arrive, that agent was
interrupted: re-run that piece of research rather than guessing its findings.

## Git

- Branch: `samad` (tracks `origin/samad`). Local commits are **not pushed yet**.
- `origin/main` already contains everything on `origin/samad`.
- No worktrees, no stashes.

## Running processes

- Production containers `ap-*` (legacy v1) — leave alone.
- Nothing of ours is running persistently yet.

## Known production problems (legacy, unfixed, owner not yet told formally)

1. Gemini prepaid credits depleted → every explanation call 429s; the "AI
   Predictions" panel is permanently empty; `/health` still says ok.
2. gateway ↔ rag gRPC "too_many_pings" reconnect loop every ~3 minutes.
3. Stale card ("Adesanya vs Kopylov — starting now") shown on the home page.

These are not being patched in v1; v2 replaces the affected components.

## Pending approvals (ask the owner; do not act without a yes)

- Push `samad` to GitHub and open a PR to `main`.
- Production cutover from v1 to v2 (when v2 is ready).
- Whether to let the BallDontLie / Pinecone / Gemini subscriptions lapse once
  v2 no longer uses them.

## Next steps (in order)

1. Read the six research reports as they land; distil into `docs/DATA_SOURCES.md`,
   `PRODUCT.md`, `COSTS.md`, `BENCHMARKS.md`; write `ROADMAP.md`.
2. Finalize the normalized schema (fighters, events, fights, fight_stats,
   identity mapping) and build the primary fight-data ingester on `Fetcher`.
3. Run the historical backfill politely (resumable; hours, in tmux).
4. Ratings + features + chronological backtest harness vs. market baseline.
5. Odds archiver (Polymarket) and prediction ledger.
6. Web app: design system, event/fight/fighter/rankings/track-record pages.
7. Deployment packaging for v2 (containers, timers, backup) — deploy only on approval.
