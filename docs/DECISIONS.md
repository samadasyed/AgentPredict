# Architecture decisions

Each entry: the decision, why, what was rejected, and what would change our mind.
Newest last. Research backing lives in `docs/research/`.

## D-001 — Build a new platform (v2) beside the legacy stack instead of evolving it

**Status:** accepted

The v1 system is a real-time odds *relay*: two pollers → gRPC → an in-memory
C++ ring buffer → a WebSocket gateway → a React SPA, with a Gemini/Pinecone
service that narrates odds moves. Investigation showed:

- It holds **no data**. There is no database; a restart forgets everything.
  No fighter, fight, or result has ever been stored, and nothing in it predicts
  a fight outcome — the "AI predictions" are explanations of price moves.
- Its one AI feature has been dead since the Gemini prepaid credits ran out
  (HTTP 429 on every call) while `/health` stayed green.
- The page a crawler sees is a 963-byte empty shell, so the site has no search
  footprint.
- Seven containers and five languages/runtimes carry a workload of roughly ten
  markets polled every few seconds.

The mission (own database, rigorous prediction engine, fighter/event pages,
SEO, near-zero cost) shares almost nothing with that design, so v2 is a new
codebase in `src/agentpredict/`. v1 keeps running untouched until the owner
approves a cutover; its Polymarket client logic and the Cloudflare-tunnel
deployment are the parts worth carrying forward.

*Rejected:* incrementally adding a database and models behind the existing
gRPC/WebSocket pipeline — it would keep every moving part that causes today's
failures while adding none of the missing value.

## D-002 — SQLite as the canonical database; raw documents kept verbatim on disk

**Status:** accepted

The whole UFC history is on the order of 10^4 fights and 10^5 stat rows — a
few tens of megabytes. SQLite (WAL mode) gives transactional integrity, zero
operational surface, single-file backup, and read concurrency for the web
process while a worker writes. Layers:

1. **Raw** — every fetched document, gzip, content-addressed under `data/raw/`,
   indexed by `raw_documents` (append-only; gives historical snapshots).
2. **Normalized** — fighters, events, fights, per-round stats, odds.
3. **Derived** — ratings, features, predictions, evaluation results.

Because raw documents are kept, the normalized layer can always be rebuilt
offline after a parser fix without re-fetching anything.

*Rejected:* Postgres (a service to run and back up for no benefit at this
size); DuckDB as the primary store (excellent for analytics, weaker for the
concurrent small writes the odds archiver makes — it remains an option for
ad-hoc analysis by attaching the SQLite file).

*Would change our mind:* multiple writers on different hosts, or data two
orders of magnitude larger.

## D-003 — Server-rendered HTML (FastAPI + Jinja2), not a client-side SPA

**Status:** accepted

Organic search is the main acquisition channel for a stats/prediction site and
the content is naturally page-shaped (fighter, event, matchup, rankings).
Server rendering makes every page crawlable and fast with no JS build chain;
charts are inline SVG generated server-side; the small amount of interactivity
(search, compare, chart tooltips) is hand-written vanilla JS. Pages are pure
functions of database state, so Cloudflare can cache them at the edge and a
static export remains possible later.

*Rejected:* keeping the React SPA (invisible to crawlers, needs a node
toolchain the host does not have); Next.js/Astro (adds a second runtime and
build system for no capability we need).

## D-004 — Deterministic statistics first; LLMs only where language is the product

**Status:** accepted (routing details pending the local-inference benchmark)

Win probabilities come from statistical models validated by chronological
backtests, never from an LLM. LLMs are confined to turning verified structured
facts into prose (scouting reports, previews), run locally in batch, with the
numbers injected by code and checked after generation. Hosted frontier models
are not part of the production path.

## D-005 — All scraping goes through one polite, caching, provenance-recording fetcher

**Status:** accepted

`agentpredict.fetch.Fetcher` enforces robots.txt, an honest User-Agent,
per-host spacing, bounded retries, and conditional revalidation, and records
every fetch. This makes good behaviour the default rather than something each
scraper must remember, and it makes ingestion idempotent and resumable: an
interrupted backfill re-run costs zero requests for documents already held.

## D-006 — No access-control bypass; schedule from Wikipedia, prices from Polymarket

**Status:** accepted for schedule, results and prices; the statistics source for new fights is an open owner decision (`DATA_SOURCES.md`)

ufcstats.com now serves a JavaScript proof-of-work page to automated readers.
We do not solve or route around it. Upcoming cards and results come from
Wikipedia (CC BY-SA 4.0, attribution in the site footer); market prices come
from Polymarket's public Gamma API. Historical per-round statistics were
loaded once from a third-party CSV mirror for development only.

Rejected: headless-browser solving of the wall (bypasses an access control);
scraping ufc.com, ESPN, Tapology or Sherdog (terms forbid it or the site
refuses automated fetches).

## D-007 — First source to describe an entity owns it; disagreements are queued, not overwritten

**Status:** accepted

Each fighter, event and bout is owned by the first source that described it.
Later sources may fill empty fields and may complete a scheduled bout with its
result; where they disagree with a stored value the difference is written to
`data_discrepancies` for review and the stored value stands.

A bout's stored fighter order is permanent, because every ledger entry's
`prob_a` refers to it. A source that lists the fighters the other way round is
mirrored on the way in. A bout first seen with its result is stored in name
order, so that the listing order (winners are usually listed first) can never
leak the outcome into a feature.

Rejected: last-writer-wins (silent data churn, and a reversed listing would
flip the meaning of published probabilities); a fixed source-priority table
(no single source is best for every field).

## D-008 — Fighter identity is matched in tiers, and loose tiers are constrained

**Status:** accepted

Names are matched exact → same words reordered → same surname with extra given
names → same surname with a respelled first name. The loose tiers apply only
to fighters active in the last four years and near the bout's weight class,
must be unique, and record the tier used in `fighter_xref.matched_by` so every
loose link can be audited. Exact namesakes are split by era.

Rejected: a single fuzzy-similarity threshold (merges unrelated fighters who
share a common surname); manual mapping only (does not scale to a weekly card).

## D-009 — A market price counts as a forecast only when the quote is firm

**Status:** accepted

A Polymarket moneyline is graded as the market's forecast only if the bid–ask
spread is at most 0.04 and at least $1,000 has traded; the probability is the
midpoint. Anything else is archived and shown flagged, never scored. Without
the rule, an empty order book would be graded as if it were an opinion.

## D-010 — Forecasts lock at 12:00 UTC on the day of the event

**Status:** accepted

For grading, each forecaster's entry for a bout is the last one issued before
12:00 UTC on the event date, hours before the first walkout anywhere in the
world. One fixed rule for every forecaster, with no dependence on unreliable
per-bout start times.

Until a card's model forecasts are in the ledger, the site shows the
results-only Elo number, labelled as a rating estimate; that number is never
graded.

## D-011 — Frontier models are allowed where a paying user covers the call

**Status:** accepted in principle (owner direction); nothing built

Amends D-004. Hosted frontier models may be used for features inside a paid
tier, and for a fixed number of shared write-ups per card, on three
conditions: the cost is capped per subscriber and in total below revenue; the
feature degrades to "allowance used" rather than to a bill; and the model
never produces or adjusts a probability. The free site must keep working with
no hosted model at all. Design in `PRODUCT.md`, "Supporter tier".

Rejected: frontier-model features on the free site (unbounded cost — the
legacy system's AI panel died when its prepaid credits ran out and nobody
noticed); paywalling forecasts (removes the public record the product is
built on).

## D-012 — Written content: templates for numbers, a local model for prose, nothing unchecked

**Status:** accepted; pipeline not built

Measured in `research/local-inference.md`. Every sentence that states a
number a reader could check (records, statistics, probabilities, the
model-versus-market line) comes from a deterministic template. Prose around
those numbers (scouting reports, "paths to victory") may be generated on this
server by `gemma4:26b-a4b-it-qat` through Ollama, one request at a time, and
is published only after an automatic check: every number in the text must
exist in the input, no field names, length in range. A failure is retried
twice with a new seed and then replaced by the template version. Generated
text is labelled as generated from our data, and the model tag, prompt
version and seed are stored with it.

News extraction into structured facts may use the same local model with a
JSON schema, but its output is a *candidate*: nothing extracted by a model
changes a forecast without a second look.

No interactive question-answering is served to the public from this
hardware (11–33 s per answer, one request at a time).

Rejected: a small local model for speed (both Qwen3.5 sizes averaged about
one factual error per output); letting the model do arithmetic (every wrong
number the chosen model produced was a subtraction or a count; inputs must
arrive with differences precomputed); a hosted model for routine content
(about the same cost as the electricity at this volume, but it adds an
account and a balance that can lapse, which is how the legacy AI panel died).
A hosted model remains an option under D-011 where someone pays for it.

The Ollama service and its model store belong to another project on this
server. The owner agreed (2026-12-06) that the chosen model may stay in that
store. Nothing else on that volume is ours to touch.

## D-013 — One hourly refresh pass under a user timer; the model is not refitted automatically

**Status:** accepted; running on the development database

`ops/refresh.sh` runs hourly and once more ten minutes before the daily lock
(D-010): verify the ledger and every published head, sync schedule and
prices, rebuild ratings, issue forecasts, append a checkpoint line, and take
one verified snapshot per day (`ops/README.md`). It is a systemd user timer,
needs no root, serves nothing, and is removed with one script.

The pass refuses to write to a ledger that fails its check. It does not
commit or push: publishing a checkpoint stays a deliberate act.

The production model's coefficients are fixed between releases. Features
move as results arrive, but refitting changes every open forecast at once
for reasons unrelated to the bouts, and makes the live record harder to
attribute. A refit is a new artifact with its own digest in every ledger
entry, done by hand, and recorded in `EXPERIMENTS.md`.

Rejected: cron (no per-run logs or overlap protection without more
scripting); a long-running scheduler process (one more thing to keep
alive); a container for the jobs (the platform has no service to isolate
yet); refitting after every card.

## D-014 — Statistics for new bouts come from a third-party mirror, as a second source

**Status:** accepted by the owner, 2026-12-06

Per-round statistics for bouts after the bootstrap file ends are read from
fight-canon-db's published per-event JSON files. Wikipedia stays the owner
of the schedule and of results (D-006, D-007); the mirror only adds
statistics, the referee and the time format to bouts we already hold, and
any disagreement about a result goes to the discrepancy queue.

The owner chose this over two alternatives laid out in `DATA_SOURCES.md`:
Wikipedia and Wikidata alone (clean, but the model's striking and grappling
inputs would stop at 2026-11-21 and decay card by card), and a paid API
that has no per-round figures at any tier.

What this accepts: the mirror's figures originate from a site that blocks
automated readers. We do not read that site and do not get around anything;
we read files a third party publishes under an MIT licence, which covers
its code and compilation and cannot clear the underlying figures. That is
tolerable for a free site that stores facts with provenance. **It must be
looked at again before the site charges anyone**, and the statistics must
stay purgeable by source.

What this risks: supply. The mirror is young and has one maintainer. If it
stops, statistics for new bouts stop, the refresh pass reports it, and the
model degrades slowly rather than failing. The Greco1899 files are the
second supply of the same figures if they resume.

Rejected: downloading the mirror's whole database (185 MB a day for a few
kilobytes of new rows); creating bouts or fighters from the mirror (two
sources able to create the same bout is how duplicates start).

## D-015 — Odds charts and AI analysis come back, built on what v2 already stores

**Status:** accepted (owner asked for both on 2026-12-06); both built

The legacy dashboard's two best-liked features were its odds-trend graphs and
the AI notes that appeared when a fight's odds moved. Both return, without
the machinery that made the old system fragile and costly.

- **Charts.** Polymarket publishes each market's price as a series. `ap
  sync-prices` copies it for every market matched to a bout (table
  `market_price_history`, a point about every ten minutes, reaching back to
  the market's opening on the first read). Bout pages draw it server-side
  with the model's forecast on the same axis; card tables carry a seven-day
  sparkline. No chart library, no websocket, no client-side state.
- **Live.** Pages about upcoming fights re-fetch themselves once a minute
  while the tab is visible (`static/site.js`; the page is complete without
  it). Prices are read hourly, and every ten minutes from the day before a
  card to the day after. The old system polled every market every few
  seconds all week to show a number that mostly did not change.
- **AI analysis.** Written by the local model (D-012) in the background pass,
  never while a visitor waits and never by a paid service: a preview per
  bout on the next card, and a note when a firm market moves four points or
  more in a day. The model writes prose around facts assembled by code; it
  never sets or changes a probability (D-004), every number in its text is
  checked against those facts, and a template version is stored when the
  check fails or the model is unavailable. Each note is labelled as machine
  written and shows its evidence. As built (`agentpredict.analysis`): the
  model reads a sheet of labelled lines, not JSON; a number passes only if it
  is printed on that sheet (a percentage as a percentage, points as points);
  a move is measured from the later of 24 hours ago or where the last move
  note ended; a preview is rewritten when the pick, the price or the
  opponent changes or a trusted price first appears; at most three notes a
  pass, three attempts a note. The check cannot catch a right number on the
  wrong thing or a claim with no number in it, which is why the facts are
  shown beside the text.

Rejected: reviving the legacy pipeline (pollers, gRPC, ring buffer,
websocket, hosted model, vector database: the audit's findings stand);
reading minute-level prices all week (thousands of stored documents a day
for lines that barely move); a model-invented "confidence" figure beside the
analysis (the old panel had one; a number nobody can check does not belong
next to a graded forecast).

A hosted frontier model for deeper analysis remains possible as a paid
supporter feature (D-011, `PRODUCT.md`), once someone is paying for it.
