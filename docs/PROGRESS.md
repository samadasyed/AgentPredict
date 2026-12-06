# Progress

What exists and works, with measurements. Nothing here is deployed:
production is still the legacy stack. Next steps are in
`ROADMAP.md`; the exact state for a new session is in `RESUME.md`.

## Before and after

| | Legacy v1 (live) | v2 (this branch) |
|---|---|---|
| What a visitor gets | A live Polymarket price chart for one card, and an AI panel that has been dead since its credits ran out | Every UFC bout since 1994, ratings, a forecast for every announced bout beside the market price, the reasons for each forecast, and a public test record |
| Stored data | None | 9,076 bouts, 808 events, 2,802 fighters, 42,322 per-round stat lines, 6,922 historical betting lines |
| Forecasts | None of its own | A tested model; 52 entries in a hash-chained ledger covering all 49 announced bouts |
| Evidence | None | Walk-forward backtest on 7,061 bouts, an untouched blind window, an independent leakage audit |
| Paid services | Gemini, Pinecone, BallDontLie | None |
| Rendering | Client-side app, blank without JavaScript | Server-rendered HTML; pages in 10–90 ms from the database; works without JavaScript |
| Tests | Legacy suites | 325 tests, lint clean |
| Screenshots | `screenshots/before/` | `screenshots/after/` |

## Shipped

**Data platform.** SQLite with numbered migrations; every fetched document
kept verbatim with its hash; a single polite fetcher (robots.txt, rate limit,
cache). Loader that links the same fighter, event and bout across sources,
keeps the first source's version, and queues disagreements. Name matching in
tiers, with the loose tiers restricted to cases that cannot collide.

**Sources.** Historical bouts and per-round statistics from a public
UFCStats-layout dataset (through 2026-11-21). Schedule, announced bouts,
cancellations and results from Wikipedia. Per-round statistics for newer
bouts, and missing fighter measurements, from a statistics mirror read one
card at a time (first pass: 8 bouts given statistics, 336 fighters matched
by card with one loose name match and none unplaced, 38 fighters given a
missing birth date, height, reach or stance, 2 birth-date conflicts
queued). Prices from Polymarket's public
API, with a rule for when a price is firm enough to count. Historical closing
lines from a public Kaggle file (through 2026-03-28).

**Ratings.** Elo and a Glicko-style system with decision-aware scoring; the
latter is stored per bout and shown on the site with its uncertainty.

**Model.** Ridge logistic regression on 29 fighter-versus-fighter
differences, symmetric by construction. Walk-forward results
(`BENCHMARKS.md`):

| Window | Model | Rating alone | Closing line (priced bouts) | Model on the same bouts |
|---|---|---|---|---|
| Development, 2012–2024, 6,035 bouts | 0.648 / 62.5% | 0.675 / 57.9% | 0.610 / 66.1% | 0.647 / 62.6% |
| Blind, 2025-01 to 2026-11, 1,026 bouts | 0.626 / 65.3% | 0.676 / 57.8% | 0.573 / 69.6% | 0.606 / 67.2% |

(log loss / accuracy.) The model beats ratings clearly and loses to the
market clearly. Gradient-boosted trees and stacking were no better. A blend
of market and model is the only thing that edged the closing line. Ten
experiments, including the failures, are in `EXPERIMENTS.md`.

**Audit.** A second reviewer recomputed features by hand for 20 random
bouts, re-ran the walk-forward, and checked ordering and odds matching: no
leakage found. Its caveats (the blind window's weaker final months, the
market comparison ending in March 2026) are recorded in `BENCHMARKS.md` and
on the site's method page.

**Ledger.** Append-only table with database triggers, a SHA-256 chain,
verification, and a checkpoint file of published heads. Forecasts lock at
12:00 UTC on the day of a card; re-issues are new entries. First entries
issued six days before UFC 335.

**Operations.** `ops/refresh.sh` under a systemd user timer: hourly and
ten minutes before each lock. One pass takes about ten seconds: ledger
check, schedule and price sync, ratings, forecasts, checkpoint, one verified
database snapshot a day.

**Website.** Home (next card with forecast bars beside the market), events,
event, bout (forecasts, what moved the model, tale of the tape, market
depth, ledger entries), fighter (rating history chart, statistics, every
bout), division ratings, scoreboard, method (model, test record,
calibration), search, sitemap. Light and dark themes, phone layout, strict
content security policy, no third-party requests. Since then: report cards,
a fighter index, feeds, odds-trend charts with a page that refreshes itself,
and AI write-ups of each fight on the next card and of price moves, written
by the local model from facts our code assembles and checked against them
(D-015). The wording across the site was redone in plain language on
2026-12-06 at the owner's request: fights, picks, "locked in", "scored", and
the model is called the In-House AI Model.

**Research on file.** Competitors and positioning, data sources and
licensing (two reports), modeling prior art, an audit of the legacy system,
and a benchmark of local language models on this server
(`docs/research/`).

## Measured along the way

- Legacy availability over retained logs: 78.2% (`research/system-audit.md`).
- Local language model for prose: 10–12 tokens/s, 48 s per scouting report,
  no invented statistics in 35 reviewed outputs, about 1 in 8 with a wrong
  derived number until the prompt forbade arithmetic
  (`research/local-inference.md`).
- A week of generated content would cost $0.02–0.03 of electricity; the same
  on the cheapest hosted model, about $0.03 (`COSTS.md`).

## Known gaps

- v2 has been the public site since 2026-12-06. The legacy containers are
  kept (the dashboard stopped, the rest idle) until the owner retires them.
- Statistics for new bouts depend on one young third-party mirror (D-014).
  Eleven booked debutants still have no height, reach or birth date.
- No alerting and no off-machine backup. Report cards are built and tested
  but none is real until the first graded card.
- The live record is empty until the first card is graded.
