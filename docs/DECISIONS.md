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
