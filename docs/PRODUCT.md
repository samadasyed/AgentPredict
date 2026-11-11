# Product strategy

Distilled from `docs/research/competitors-and-product.md`, which
holds the evidence, URLs, and SERP tests. This page is the decision record.

## Positioning

> **AgentPredict MMA is the public scoreboard for UFC forecasting.** For every
> fight: a frozen model probability beside prediction-market and sportsbook
> prices, graded after the bell, with the full ledger open to verify and
> download.

Why this and not "AI UFC predictions":

- "Transparent AI UFC predictions" is already crowded (ten-plus indie sites;
  the strongest claims ~95k monthly visits and sells an API).
- Every track record found is **self-reported** — no tamper-evident
  timestamps, no baselines, no intervals. Verifiability is the open gap.
- Public models lose to the closing line (the best competitor's own numbers:
  65.3% model vs 70.0% closing favourite). "We beat the books" is the wrong
  promise; "here is who has actually been right, including the market" is an
  honest one that still gives people a reason to come back.
- Nobody has published a calibration study of Polymarket/Kalshi UFC prices or
  an independent audit of the Elo-based official rankings. Both are cheap for
  us and linkable.

## Who it is for

1. Prediction-market and sports bettors who want a fair probability and to
   know how far to trust each source of one.
2. Stats-minded fans who want ratings, matchup numbers, and fighter histories
   without ads, account walls, or hype.
3. Modellers, writers, and podcasters who need a citable number and a dataset.

## What we build, in order

| # | Feature | Why it earns its place |
|---|---|---|
| 1 | Server-rendered pages with permanent URLs: events, bouts, fighters, divisions | Precondition for search and sharing; today a crawler sees an empty shell |
| 2 | Tamper-evident forecast ledger + public scoreboard (model, markets, naive baselines; Brier, log loss, accuracy, calibration, intervals) | The one thing no competitor has; gains value only with elapsed time, so it starts first |
| 3 | Market panel and permanent price archive per bout | Extends what v1 already polls; a self-collected prediction-market history compounds weekly |
| 4 | Independent ratings with uncertainty; rating-history charts; rankings audit | Required model input; division pages match live queries |
| 5 | Bout pages with computed matchup analytics (opposition-adjusted rates, what moved the model's number), sample sizes shown | Makes pages non-thin with facts unique to this site |
| 6 | Auto-generated report card (Monday) and card preview (Tuesday), every number checked against the database | Fresh content on the UFC cadence |
| 7 | No-account retention: Atom feeds, ICS calendar, share images, later a weekly email | Turns search visits into habit at ~zero cost |
| 8 | Open data: downloadable ledger, ratings, market snapshots; read-only JSON | Backlinks and trust; seeds a data business |

## What we deliberately do not build (and why)

- **AI chat** — per-query cost, abuse surface, hallucination risk on a site
  whose asset is accuracy; no evidence it retains anyone.
- **Paywalled or blurred picks; ROI / "units" claims** — destroys the trust
  the strategy rests on, and variance humiliates ROI claims within a season.
- **Other promotions, translations, accounts, pick'em, forums, news
  aggregation, live round-by-round stats, mobile apps.**
- **Hypothetical A-vs-B pages for every fighter pair** — the textbook case of
  scaled thin content. (An on-demand compare tool that is `noindex` is fine.)
- **"AI explains why the odds moved"** (v1's feature) — unfalsifiable and
  silent most of the week. Replaced by a factual movement log.
- **Real-time streaming** — minutes-level polling into cached pages serves
  every use case with a fraction of the failure modes.

## The weekly loop (why people return)

| When | What changes on the site |
|---|---|
| Bout announced | Bout page created: ratings, stats, first forecast flagged "early" |
| Sun/Mon after an event | Report card: every forecaster graded; ratings updated; scoreboard |
| Tuesday | New card's forecasts frozen; "largest model–market disagreements" |
| Wed–Fri | Market movement log; replacements and weigh-in misses; versioned re-issues |
| Saturday pre-card | Final forecasts locked; ledger head published |

The hook is the running contest between the model and the market — shown
with the same weight when the model loses.

## SEO page types (priority order)

Bout pages (published early; undercards and early-week queries are thinly
contested) → permanent event pages and report cards → ratings/division pages
→ evergreen data studies ("how often do UFC favourites win", "are Polymarket
UFC odds accurate", "does reach matter") → fighter pages for the long tail
only → track record and methodology.

Rules that keep programmatic pages legitimate: unique computed data on every
indexed page; no boilerplate text; `noindex` for fighters with fewer than two
recorded bouts; one canonical URL per entity for life; visible "as of" times;
schema.org `SportsEvent` / `Person` / `BreadcrumbList` / `Dataset`.

Expectation, stated honestly: low thousands of monthly visits in the first six
months for a UFC-only English site; links will come from the data studies, not
bout pages.

## Monetization (later, in order of feasibility)

1. Nothing until there is an audience and a season of ledger.
2. Sponsorship / a paid data tier (bulk history, higher-rate API, commercial
   licence) once the open data has users.
3. Prediction-market referrals where terms allow; sportsbook affiliates only
   with state-by-state licensing care — not early.

Betting-adjacent hygiene from day one: 18+/21+ and responsible-gambling
notice, "information, not advice", no guarantees, affiliate disclosure if ever
relevant.

## Longer-term opportunities

- The **ledger + market archive** as a citable public dataset (Dataset
  Search, Kaggle/HF mirrors pointing back to us).
- A small **forecast API** and embeddable "model vs market" widget.
- A standing **"who forecasts UFC best" league table** that other modellers
  can submit to (probability-scored, hash-committed) — turns competitors into
  contributors. Needs accounts; year two.
- **Calibration reports on prediction markets** as recurring research.
