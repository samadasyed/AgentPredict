# AgentPredict MMA

**UFC fight predictions next to the betting market's, locked in before every card and scored in public after.**

AgentPredict keeps its own database of every UFC fight since 1994, rates every
fighter, and gives a win chance for each announced fight from a model trained
on that history. Each pick is shown beside Polymarket's price, written to a
record that cannot be quietly edited, and scored against the result once the
card is over. The market is scored by the same rules, so anyone can see who is
picking better.

> Live deployment: **https://agentpredictmma.com**

![The home page: the next card with the model's pick, the market's price and a seven-day trend for every fight](docs/screenshots/after/home-desktop.png)

## Features

- **A pick for every fight** — the In-House AI Model is a logistic regression
  on 29 differences between two fighters (ratings, age, UFC experience, reach
  and height, striking, grappling), each computed only from fights that
  happened before the one being predicted. Every fight page shows which
  factors lean which way.
- **Locked in, then scored** — picks go into an append-only, hash-chained
  ledger and lock at 12:00 UTC on fight day. The ledger's latest fingerprint
  is committed to this repository
  ([`ledger/checkpoints.jsonl`](ledger/checkpoints.jsonl)), and the site
  serves the whole ledger with a short standard-library script that
  re-checks it. After each card a report card says who picked what, fight by
  fight, misses included.
- **The market, scored by the same rules** — Polymarket's price counts as the
  market's pick when enough money has traded to trust it. The scoreboard
  compares model and market on accuracy, log loss and Brier score.
- **Honest about how good it is** — on a blind test of 1,026 fights
  (2025–2026) the model picked 65.3% of winners against 57.8% for ratings
  alone. On the 603 of those fights with betting odds, the odds picked 69.6%
  and the model 67.2%. The model does not beat the market, and the site says
  so on its [How it works](https://agentpredictmma.com/methodology) page.
- **Odds trend charts** — each fight's Polymarket price since the market
  opened, with the model's pick on the same axis, drawn on the server as SVG.
  Pages about upcoming fights refresh themselves every minute.
- **AI analysis with guardrails** — a language model running on the same
  server writes a short preview of each fight and a note when a trusted price
  moves 4 points in a day. It is given a sheet of facts assembled by code and
  only puts them into words: it never sets a percentage. Code checks every
  number, name and claim against the sheet before anything is published, and
  a fixed template is used if three attempts fail. No hosted AI service, no
  API bill.
- **Its own data** — 9,027 fights, 2,802 fighters and 799 events, with
  per-round statistics, Glicko-style ratings per division, and the source
  document behind every row kept on disk.
- **A small, fast site** — server-rendered pages, no client framework and no
  build step, a strict content security policy, nothing loaded from another
  host, light and dark themes, an Atom feed and a calendar file.

![A fight page: win probability, odds trend and the AI analysis with the facts behind it](docs/screenshots/after/bout-desktop.png)

## Architecture

```
 Wikipedia              fight-canon-db           Polymarket (Gamma + CLOB)
 schedule, results      per-round statistics     prices, price history
      │                        │                          │
      └────────────────────────┼──────────────────────────┘
                               ▼
        polite fetcher ──► raw store (every source document, content-addressed)
                               ▼
                 SQLite database (WAL, numbered migrations)
            ┌──────────────────┼────────────────────┐
            ▼                  ▼                    ▼
        ratings          In-House AI Model     language model (Ollama)
     (Elo, Glicko)     (logistic regression)   fact sheet → write-up → check
            │                  │                    │
            │                  ▼                    │
            │      forecast ledger (append-only,    │
            │      hash-chained) ──► checkpoints    │
            │      committed to this repository     │
            └──────────────────┼────────────────────┘
                               ▼
              FastAPI + Jinja2 site (read-only, one container)
                               ▼
                Cloudflare Tunnel ──► agentpredictmma.com
```

Everything above the site is one command-line tool, `ap`, run by two systemd
timers: a full pass every hour (ledger check, schedule, statistics, prices,
ratings, picks, AI analysis, report cards, a verified backup) and a
price-only pass every ten minutes around a card. The site is a single
container that opens the database read-only. There is no message bus, no
queue and no paid service.

## Quickstart — no API keys needed

Builds the database from public sources and serves the site locally. Needs
Python 3.12+ and [uv](https://docs.astral.sh/uv/); the whole thing takes
about a minute.

```bash
uv sync --extra model --extra web

# every UFC fight since 1994, with per-round statistics
git clone https://github.com/Greco1899/scrape_ufc_stats data/external/greco1899_scrape_ufc_stats

uv run ap migrate
uv run ap ingest-csv data/external/greco1899_scrape_ufc_stats
uv run ap sync-schedule      # upcoming cards and recent results
uv run ap sync-markets       # Polymarket prices
uv run ap rate               # ratings
uv run ap train              # fit the model
uv run ap forecast           # lock in a pick for every announced fight
uv run ap serve              # → http://127.0.0.1:8600
```

`uv run ap --help` lists the rest: `sync-stats`, `sync-prices`, `analyze`
(needs a local [Ollama](https://ollama.com) model; without one it writes from
the template), `grade`, `backtest`, `verify-ledger`, `backup`.

## Data sources

| Source | Used for | Key |
|---|---|---|
| Wikipedia | Schedule, fight announcements, cancellations, results (CC BY-SA 4.0) | none needed |
| [Greco1899/scrape_ufc_stats](https://github.com/Greco1899/scrape_ufc_stats) | Historical fights and per-round statistics, loaded once | none needed |
| [fight-canon-db](https://github.com/jadevit/fight-canon-db) | Per-round statistics and measurements for new fights | none needed |
| Polymarket (Gamma + CLOB) | Market prices and price history | none needed |
| Kaggle `mdabbert/ultimate-ufc-dataset` | Historical betting odds, for testing the model only (CC BY 4.0) | none needed |

All requests go through one rate-limited fetcher that respects `robots.txt`
and keeps a copy of every document it reads. Licensing and the alternatives
that were turned down are in [docs/DATA_SOURCES.md](docs/DATA_SOURCES.md).

## Production

One container for the site behind a Cloudflare Tunnel, plus the two timers on
the host. `ops/web/` builds the image, previews it on loopback, and switches,
releases or rolls back the live site; each script that touches the live site
only describes what it would do unless given an explicit flag, and backs out
by itself if the site does not answer afterwards. Details:
[ops/README.md](ops/README.md).

## Tests

```bash
uv run pytest -q                 # the test suite
uv run ruff check src tests      # lint
```

Both run on every push, along with a check that the published ledger
checkpoints only ever grow
([.github/workflows/ci.yml](.github/workflows/ci.yml)).

## Repository layout

| Path | What it is |
|---|---|
| `src/agentpredict/ingest/` | Loaders for each source, name matching, the discrepancy queue |
| `src/agentpredict/markets/` | Polymarket prices, price history, and the rule for when a price can be trusted |
| `src/agentpredict/ratings/` | Elo and Glicko-style ratings, stored per fight |
| `src/agentpredict/modeling/` | Features, the model, the walk-forward backtest |
| `src/agentpredict/analysis/` | AI write-ups: fact sheet, prompts, the check, the template fallback |
| `src/agentpredict/web/` | The site: routes, queries, server-side charts, templates, static files |
| `src/agentpredict/` (top level) | Ledger, forecasting, grading, fetcher, raw store, backups, the `ap` command |
| `tests/` | The test suite |
| `ops/` | The hourly pass, systemd timers, the site container and its switch scripts |
| `ledger/` | Published ledger checkpoints |
| `docs/` | Decisions, the model, benchmarks, experiments, data sources, costs, roadmap |
| `research/` | Modeling experiments and the benchmark of local language models |
| `agents/` `engine/` `rag/` `gateway/` `dashboard/` `proto/` `scripts/` | The first version: a real-time odds dashboard (pollers → C++ engine → WebSocket → React). Replaced, kept for reference |
| `agentdocs/` `humandocs/` `handoff/` | Documentation of that first version |

## Docs

- How the model works, what it gets wrong and how to rebuild it:
  [docs/MODEL.md](docs/MODEL.md). Headline numbers:
  [docs/BENCHMARKS.md](docs/BENCHMARKS.md). Every experiment, including the
  ones that failed: [docs/EXPERIMENTS.md](docs/EXPERIMENTS.md).
- Why it is built this way, and what was rejected:
  [docs/DECISIONS.md](docs/DECISIONS.md).
- Running it: [ops/README.md](ops/README.md).
- What is next: [docs/ROADMAP.md](docs/ROADMAP.md).

## Notes

- This project is not affiliated with the UFC, any other MMA promotion, or
  Polymarket. Event and fighter names are factual references.
- Predictions are information, not betting advice, and nothing here is a
  guarantee.
- The code is MIT-licensed. The data it reads belongs to its sources and
  keeps their licenses.

## License

[MIT](LICENSE)
