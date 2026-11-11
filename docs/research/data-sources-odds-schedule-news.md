# Data sources: odds, prediction markets, schedule, news context

Research date: 2026-12-05. Scope: betting odds and prediction-market data (historical and live), upcoming-card/schedule sources, and news/context sources. Fight and fighter statistics are covered by a sibling document.

Everything marked **verified** was fetched and inspected on 2026-12-05 with an honest non-browser User-Agent (`mma-data-research/0.1 (source evaluation; low-volume; python-urllib)`), at most 16 requests per host, at least 1.6 s apart, obeying robots.txt. Raw samples are in `data/samples/<source>/`, scripts and the request ledger in `data/scratch/odds/`. Nothing was signed up for, paid for, or bypassed.

Terms-of-use quotes were read from the live pages by research sub-agents; I re-read The Odds API terms, the Polymarket ToS and the Polymarket rate-limit page myself. Several quotes are clause fragments because the fetch tool truncates long passages. None of this is legal advice.

---

## 1. Executive recommendation

The single most important finding is a split between what is technically reachable and what the terms allow. ESPN, ufc.com, the UFC live feed and Kalshi all serve excellent data to an anonymous client, and all four prohibit automated or commercial use in their terms. Under the stated policy (no ToS violations) they are not usable without permission. The recommendations below use only sources whose terms permit our use; the restricted ones are listed as owner-decision fallbacks.

### 1.1 Historical market baseline (for chronological backtests)

| Period | Source | Status |
|---|---|---|
| 2010-03 to 2026-03 | **Kaggle `mdabbert/ultimate-ufc-dataset`** (downloaded) | Primary. CC BY 4.0. 7,177 fights, 6,924 with both moneylines. |
| 2008-01 to 2020-03 | `iankotliar/UFC_Final` (downloaded) | Cross-check only. 12 books including Pinnacle, but no licence. |
| 2024-04 to today | **Polymarket Gamma + CLOB backfill** | Primary for 2026-03 onward and as a second market from 2025. Full cards from about March 2025. |
| 2020-06 to today | The Odds API historical snapshots (paid) | Recommended upgrade: about $30 to $59 one-off for multi-book closing lines including Pinnacle. |

- Use the Kaggle file as the baseline for 2010 to March 2026. Its market log loss is 0.608 and favourite win rate 66.6% (section 3.1), which is the number our model has to beat.
- The Kaggle file stops at 2026-03-28 and has 218 missing-odds fights in 2023 and 2024. Fill both gaps from Polymarket, which has per-fight price history at 1-minute resolution back to April 2024.
- **Backfill Polymarket now.** The CLOB currently serves 1-minute history for markets from April 2024, but the documented retention guarantee for fine-grained data is far shorter (section 3.3). Archive it before it is thinned.
- If the owner will spend $30 to $59 once, The Odds API historical endpoint gives licensed, storable multi-book snapshots from 2020-06-06. That is the only clean way to get sharp-book (Pinnacle) closing lines and opening lines.

### 1.2 Live odds (shown on site and archived)

1. **Polymarket** (keep, free). Poll Gamma for discovery and CLOB for prices; archive every poll. Apply a liquidity filter: a week out, undercard spreads were up to 0.34 wide (section 3.3).
2. **The Odds API** for sportsbook lines. Free tier is 500 credits per month, which is about 16 one-region moneyline polls per day; the $30 tier removes the constraint. Terms explicitly allow commercial display and indefinite storage.
3. Fallback: BALLDONTLIE odds endpoints (existing vendor, GOAT tier at $39.99 per month per the vendor page).
4. Not usable without written permission: Kalshi (terms limit API data to the member's own trading), ESPN/DraftKings odds, ufc.com odds, BestFightOdds (no licence granted, no API).

### 1.3 Schedule, bout list, changes

1. **BALLDONTLIE** (existing, paid, licensed) as the structured feed.
2. **Wikipedia** per-event pages (CC BY-SA 4.0) as the free cross-check. The UFC 335 page matched the official card bout-for-bout and its Background section explained both replacements with citations.
3. **Polymarket event listings** as a change detector: a replaced bout's market resolves 50-50 and a new event appears. This caught both replacements this week (section 3.3).
4. **The Odds API events** as a fourth signal once we have a key.
5. Worth an enquiry: **Tapology's official API** (a public-facing plan exists; pricing not found). It is likely the earliest structured source for announcements.
6. Owner decision required: ESPN site/core API and the UFC live-event JSON feed are the richest sources (bout order, card segment, weigh-in field, records, results) and are trivially ingestible, but both sets of terms prohibit automated access.
7. Blocked: **ufcstats.com now serves a JavaScript proof-of-work challenge** to plain HTTP clients. I did not attempt to solve it.

I could not measure which source is earliest: that needs weeks of polling. Recommendation: store a first-seen timestamp per source for every bout and change, so we have our own lead-time data within a few events.

### 1.4 News and context for fighter knowledge profiles

- **Wikipedia fighter and event articles** are the only free-text source with a licence that clearly allows our use (CC BY-SA 4.0; attribute and link).
- **RSS feeds** (MMA Fighting, Sherdog, ESPN, UFC.com) work, but every outlet's terms that could be read prohibit automated collection or aggregation, and Disney's prohibit AI use outright. Compliant use is limited to what a feed reader does: headline, link, timestamp, shown with attribution. Use headlines as change triggers (withdrawals, weigh-in misses), not as LLM corpus.
- **Reddit**: do not use. robots.txt disallows everything and commercial or AI use needs a written agreement.
- For richer LLM context, the realistic options are a licensed feed or our own structured data (stats, odds movement, results) turned into text by our own models.

---

## 2. Comparison table

Legend for Terms: OK = terms permit our intended use; Restricted = reachable but terms prohibit automated or commercial use; Silent = no licence either way; Blocked = technical control in place.

### 2.1 Odds and prediction markets

| Source | Cost | Coverage | History depth | Opening / closing | Freshness | Terms | Ingestion | Lock-in / sustainability |
|---|---|---|---|---|---|---|---|---|
| Kaggle mdabbert (file) | Free | UFC, 1 price per side, plus method props | 2010-03-21 to 2026-03-28 | Closing-ish only, book unspecified | Stale since 2026-04-01 | OK (CC BY 4.0) | CSV, trivial | Hobby maintainer; treat as frozen snapshot |
| iankotliar/UFC_Final (file) | Free | UFC, 12 books incl. Pinnacle | 2008-01-19 to 2020-03-14 | Near-closing (16 h before last post) | Frozen 2020 | Silent (no licence) | CSV; winner/loser column layout leaks the target | None; internal validation only |
| jansen88/ufc-data (file) | Free | UFC, favourite/underdog decimal | Odds 2014-11 to 2023-09 | Unspecified | Frozen 2023 | Silent (no licence) | CSV | Redundant with the above |
| Polymarket API | Free | All UFC bouts since ~2025-03; main cards from 2024-04; props since 2025-11 | 2024-04 onward, 1-minute bars today | Full path, so both | Real time | OK for API use by non-professional entities; redisplay not expressly licensed | JSON, no key | Endpoint churn (two deprecations seen); retention not guaranteed |
| The Odds API | Free 500 credits/mo; $30 for 20K | MMA moneyline, some totals; US/UK/EU/AU books incl. Pinnacle | 2020-06-06 onward (paid) | Any snapshot time, 5 to 10 min grid | 60 s pre-fight | OK (commercial display and storage allowed) | JSON, key | Low; standard schema |
| BALLDONTLIE odds | $39.99/mo tier | Caesars, DraftKings, FanDuel, Kalshi; props | Opening endpoint; current and last season | Opening and current | Vendor-defined | OK (paid licence) | JSON, key, already integrated | Medium; single vendor |
| Kalshi API | Free, no key | Every UFC bout since UFC 315 (2025-05-10); 849 settled events | 1-minute candles incl. bid/ask | Full path | Real time | Restricted (own trading only; no storing or sharing) | JSON, no key | Needs written permission |
| ESPN core API odds | Free, no key | DraftKings open/close now; up to 12 books historically | Patchy: 2019 and 2024 present, 2026-05 empty | Open, close, current | Minutes | Restricted (Disney terms) | JSON, no key | Undocumented; can vanish |
| ufc.com event page odds | Free | One line per bout | Current card only | Current | Hours | Restricted (UFC terms) | HTML | n/a |
| BestFightOdds | Free site | 6 books plus Polymarket and Kalshi; props | 2007 onward on site | Open and closing range | Minutes | Silent (one-line terms; no API; widget only) | HTML, 3.4 MB homepage | Ask for a licence before any use |
| FightOdds.io | Free site | Many books | Unknown | Unknown | Unknown | Not verified (JS-only, terms unreadable) | Undocumented GraphQL | Treat as unlicensed |
| OddsPortal | Free site | Many books | Years | Open and close | Minutes | Restricted (scraping and commercial use prohibited) | JS-heavy | Do not use |
| Action Network | Freemium | US books | Unknown | Unknown | Minutes | Restricted (from search snippet) | 403 on terms page | Do not use |
| Olivier Sports Data | $159 one-off | 7 books, props | 2018-01 to 2026-06 | Opening and closing | Frozen | OK for single commercial user | CSV | Unverified vendor |
| Mendeley 5mygfmbjsj | Free | UFC no-vig closing, 3+ books | 2023 to 2026 | Closing only | Published 2026-11-01 | OK (CC BY 4.0) | CSV; download returned 502 twice | Retry later |

### 2.2 Schedule and bout announcements

| Source | Cost | What it gives | Bout order | Changes / replacements | Terms | Notes |
|---|---|---|---|---|---|---|
| BALLDONTLIE | Paid (existing) | Events, fights | See sibling doc | Vendor-dependent | OK | Already integrated |
| Wikipedia | Free | Event list back to UFC 1, per-event card, Background narrative | Yes (table order, card sections) | Yes, with citations | OK (CC BY-SA 4.0) | Volunteer-edited; UFC 335 edited same day |
| Polymarket events | Free | One event per bout with weight class and card segment in the title | Segment only | Yes (50-50 resolution, new event) | OK for API use | Listings start about 2 weeks out |
| ESPN site + core API | Free | Card, `matchNumber`, `cardSegment`, records, results, method | Yes | Yes (`lastUpdated`) | Restricted | Best structured free source technically |
| UFC live-event feed (CloudFront) | Free | `FightOrder`, `CardSegment`, `WeighIn`, corner, DOB, reach, results | Yes | Yes | Restricted | Official; what ufc.com itself renders |
| ufc.com HTML | Free | Card, odds, ranks, segment times | Yes | Yes | Restricted | robots.txt `crawl-delay: 15` |
| ufcstats.com | Free | Upcoming events and cards | Yes | Late | Blocked | JavaScript proof-of-work challenge |
| Tapology | Site free; API plan | Earliest rumoured and confirmed bouts | Yes | Yes | Site: Restricted. API: licensed plans | 403 on terms; enquire about API |
| Kalshi events | Free | One event per bout | No | Stale listings seen | Restricted | Uses legal names |

### 2.3 News and context

| Source | Feed | Content | robots.txt signal | Terms | Usable as |
|---|---|---|---|---|---|
| Wikipedia | Action API or page HTML | Full article text | `/wiki/` allowed; `/w/` and `/api/` disallowed for crawlers | CC BY-SA 4.0 | LLM context with attribution; excerpts with share-alike |
| MMA Fighting | `https://www.mmafighting.com/rss/index.xml` | Atom, 10 items, full text | Blocks `anthropic-ai` and many AI agents by name | Not verified | Headline and link only |
| Sherdog | `https://www.sherdog.com/rss/news.xml` | RSS, 50 items, one-line excerpts | Allows all | Prohibits automated systems and aggregation | Headline and link only, cautiously |
| ESPN MMA | `https://www.espn.com/espn/rss/mma/news` | RSS, 21 items, excerpts | Blocks AI agents by name | Feed display allowed with link; AI use prohibited | Display feed items with link; never LLM input |
| UFC.com news | `https://www.ufc.com/rss/news` | RSS, 30 items, short teasers | `crawl-delay: 15` | Prohibits robots and database building | Headline and link only, cautiously |
| MMA Junkie | `https://mmajunkie.usatoday.com/feed` | HTTP 402 "Access Restricted" | Blocks Claude and GPT agents by name | Not verified | Not usable |
| Bloody Elbow | `https://bloodyelbow.com/feed/` | HTTP 402 reported | n/a | Not verified | Not usable |
| Cageside Press, MMA Weekly | `/feed/`, `/feed` | Full text reported | Standard WordPress rules | Not verified | Headline and link only until terms are read |
| Reddit r/MMA | n/a | n/a | `Disallow: /` | Commercial and AI use need written approval | Not usable |

---

## 3. Per-source details for ingestion

### 3.1 Kaggle `mdabbert/ultimate-ufc-dataset` (downloaded)

- **On disk:** `data/external/kaggle_mdabbert_ultimate_ufc/ufc-master.csv` (3.2 MB) and `upcoming.csv`.
- **Download (no account needed, verified):** `GET https://www.kaggle.com/api/v1/datasets/download/mdabbert/ultimate-ufc-dataset` returns a 302 to a signed Google Storage zip. Metadata: `GET https://www.kaggle.com/api/v1/datasets/view/mdabbert/ultimate-ufc-dataset`.
- **Licence:** Kaggle metadata `licenseName` = "Attribution 4.0 International (CC BY 4.0)". The GitHub mirror `shortlikeafox/ultimate_ufc_dataset` is Apache-2.0. The author states odds come from bestfightodds.com and stats from ufcstats.com, so the licence covers the compilation; the underlying sites did not license it.
- **Version:** 181, last updated 2026-04-01.
- **Shape:** 7,177 rows, 118 columns, one row per fight, no duplicate `(R_fighter, B_fighter, date)`.
- **Date range:** 2010-03-21 to 2026-03-28, about 440 to 520 fights per year from 2014.
- **Odds columns:** `R_odds`, `B_odds` (American moneyline), `R_ev`, `B_ev` (profit on a $100 stake; consistent with the odds in 99.8% of rows), and method props `r_dec_odds`, `b_dec_odds`, `r_sub_odds`, `b_sub_odds`, `r_ko_odds`, `b_ko_odds`.
- **Outcome columns:** `Winner` (Red 4,145, Blue 3,024, Draw 5, No Contest 3), `finish`, `finish_round`, `finish_round_time`, `total_fight_time_secs`.

Missingness:

| Field | Missing | Note |
|---|---|---|
| `R_odds` / `B_odds` | 240 / 239 (3.3%) | 218 of them in 2023 and 2024; 65 event dates affected, 2 events entirely |
| `finish` | 238 | |
| `finish_round` | 622 | |
| Method prop odds | 1,115 to 1,389 | None before 2012; 70% to 81% coverage in 2023 and 2024 |

Sanity checks (script `data/scratch/odds/analyze_mdabbert.py`):

- No American odds in the invalid range between -100 and +100.
- Median overround 1.037; 14 rows below 1.0 and 11 above 1.15 are suspect and should be dropped (26 rows fall outside 1.0 to 1.12).
- Favourite win rate 66.6% over 6,796 non-pick'em fights.
- Market accuracy 66.1%, log loss 0.608, Brier 0.2105 with proportional de-vig.
- Calibration is good up to 0.70 and shows favourite-longshot bias above it:

| Favourite no-vig probability | n | Mean implied | Actual win rate |
|---|---|---|---|
| 0.50 to 0.55 | 999 | 0.524 | 0.523 |
| 0.55 to 0.60 | 1,328 | 0.576 | 0.566 |
| 0.60 to 0.65 | 1,172 | 0.625 | 0.622 |
| 0.65 to 0.70 | 1,174 | 0.674 | 0.670 |
| 0.70 to 0.75 | 934 | 0.725 | 0.741 |
| 0.75 to 0.80 | 693 | 0.775 | 0.831 |
| 0.80 to 0.85 | 420 | 0.823 | 0.864 |
| 0.85 to 0.90 | 176 | 0.871 | 0.903 |

- Per-year market log loss ranges from 0.586 to 0.642 (2010 to 2025). Use the same year's market number when judging a model on a given test year.
- Red corner wins 2.2 points more often than its implied probability in every era (57.9% vs 55.7%). Red is the favourite in about 62% of fights, so this is mostly the favourite-longshot bias, but check it before using corner as a feature.
- Cross-check against the Kotliar multi-book file on 3,884 matched fights: correlation of no-vig winner probability 0.979, mean absolute difference 0.026; 49 fights differ by more than 0.10 and need manual review.
- One-fight cross-check against BestFightOdds: Adesanya vs Pyfer is -130 / +102 in the file and BFO's closing range is -145 to -130 / +102 to +122. So the file holds a closing-range price, but which book and exact time is not documented.

Quirks:

- The file carries pre-computed fighter features (`R_avg_SIG_STR_landed` and so on). Do not use them without a leakage audit; take only names, date, odds and outcome.
- Dates are US local dates. BestFightOdds shows the same event one day later. Join on normalised names with a tolerance of one to two days.
- Column names changed between Kaggle versions (older `R_fighter`, newer camel-case in some mirrors). Pin the version.

### 3.2 `iankotliar/UFC_Final` and `jansen88/ufc-data` (downloaded, unlicensed)

**Kotliar**

- **On disk:** `data/external/iankotliar_ufc_final/odds_w_outcomes_one_row_per_fight.csv` (4,702 fights, 67 columns) and `odds_w_outcomes.csv` (one row per bet side).
- **Source URLs:** `https://raw.githubusercontent.com/iankotliar/UFC_Final/master/data/datasets_for_analysis/final_datasets/<file>`.
- **Range:** 2008-01-19 to 2020-03-14. No duplicates.
- **Books (decimal odds):** 5Dimes, Bet365, BetDSI, BetOnline, BookMaker, Bovada, Intertops, Pinnacle, SportBet, SportsInt, Sportsbook, William_H, plus `meanodds`.
- **Pinnacle coverage:** 98% to 100% in every year except 2009 (78%). Median overround: Pinnacle 1.025, 5Dimes 1.020, Bovada 1.052.
- **Market quality:** Pinnacle log loss 0.6156 on 4,619 fights; mean-of-books 0.6161 on the same fights.
- **Timing:** per the author, odds are "as of 16 hours before the final time odds were posted", so near-closing, not closing.
- **Leak hazard:** columns are `<book>_win` and `<book>_lose`, keyed to the eventual winner. Re-key to fighter A/B before any modelling.
- **Licence:** none in the repo (last push 2020-05-26). Use for internal validation only; do not redistribute or display.

**jansen88**

- **On disk:** `data/external/jansen88_ufc_data/complete_ufc_data.csv`. 7,340 fights 1994 to 2023-09-16; 3,502 with odds from 2014-11-07.
- `favourite_odds` / `underdog_odds` in decimal, scraped from betmma.tips. Median overround 1.010, which suggests best-price or averaged odds rather than one book.
- No licence. Adds nothing over the two files above.

### 3.3 Polymarket (verified)

Hosts: Gamma `https://gamma-api.polymarket.com`, CLOB `https://clob.polymarket.com`, Data API `https://data-api.polymarket.com`. No key.

**User-Agent.** The honest non-browser UA above returned HTTP 200 on all three hosts. The note in `agentdocs/PolymarketAPI.md` that a browser UA is required is stronger than necessary; I did not test library-default UAs. Switch the client to an honest identifying UA.

**Discovery**

- Open fights: `GET /events/pagination?tag_slug=ufc&closed=false&limit=100` returns `{data: [...], pagination: {hasMore, totalResults}}`. Today: 47 events, of which 10 are UFC 335 bouts and 37 are futures or "who fights next" events. Response is 2.5 MB; cache 300 s (`Cache-Control: public, max-age=300`).
- Closed fights: `closed=true&order=startDate&ascending=true&limit=<n>&offset=<k>`. Today `totalResults` = 869.
- One event: `GET /events/slug/<slug>` (no deprecation header).
- `GET /markets?slug=...` still answers but carries `deprecation: true` and `sunset: Fri, 01 May 2026`. Do not build on it.
- Event fields used: `id`, `slug`, `title`, `startDate` (listing creation), `createdAt`, `startTime` (scheduled start), `endDate`, `closed`, `volume`, `liquidity`, `openInterest`, `markets[]`.
- Market fields used: `conditionId`, `question`, `sportsMarketType`, `outcomes`, `outcomePrices`, `clobTokenIds` (all three are JSON strings), `gameStartTime`, `closedTime`, `bestBid`, `bestAsk`, `spread`, `lastTradePrice`, `volume`, `umaResolutionStatus`, `feesEnabled`, `description` (resolution rules).

**Coverage by era (verified by sampling the closed list at eight offsets)**

| Era | Listing shape | Bouts per card | Market types |
|---|---|---|---|
| 2024-04 (UFC 300) to about 2025-02 | One event per card, title such as "UFC 300" | 5 to 7 (main card) | `moneyline` |
| About 2025-03 to 2025-11-08 | One event per card | 12 to 15 (full card) | `moneyline` |
| 2025-11-15 (UFC 322) onward | One event per bout, title `"<card>: <A> vs. <B> (<weight>, <segment>)"` | Full card | `moneyline`, `totals`, `ufc_go_the_distance`, `ufc_method_of_victory`; from about 2026-09 also `ufc_method_of_finish`, `ufc_round_of_finish`, `ufc_round_of_victory` |

- The tag also includes Dana White's Contender Series, parlay cards, "mentions" markets and non-UFC cards (for example an MVP boxing card). Filter on `sportsMarketType == "moneyline"` and a two-name `outcomes` array.
- In the per-card era `gameStartTime` is null and outcomes are surnames only (and occasionally misspelled, for example "Dos Stanos").
- Volume: early 2024 cards traded $1K to $50K in total; by 2026 individual prelim bouts show $90K to $900K and main events $2M to $18.6M (UFC 329 Holloway vs McGregor).

**Resolution rules** (from a market `description`): the named fighter's outcome wins if he "is officially declared the winner"; a draw, no contest, cancellation or postponement beyond a stated date resolves "50-50". Cancelled bouts therefore appear as closed markets with `outcomePrices` `["0.5","0.5"]`. Exclude them from calibration sets.

**Price history** (`GET https://clob.polymarket.com/prices-history`), tested on the Allen vs Costa moneyline from 2026-05-16 (token `4427350875...2412`, sample `market_allen_costa_moneyline.json`) and on Gaethje vs Holloway from UFC 300:

| Request | Result |
|---|---|
| `market=<token>&interval=max&fidelity=720` | 200; 43 points at 12 h spacing over the market's whole life |
| `interval=max&fidelity=60`, or `interval=max` with no fidelity | 200 with `{"history":[]}` (silent empty result) |
| `startTs=&endTs=&fidelity=1` over 38 h, 7 days, 14 days | 200; 2,265 / 10,046 / 20,099 points at 60 s spacing |
| `startTs=&endTs=&fidelity=60` over 14 days | 200; 335 hourly points |
| `startTs=&endTs=` over 21 days, any fidelity | 400 `"invalid filters: 'startTs' and 'endTs' interval is too long"` |
| UFC 300 market, 2024-04-13, 32 h at `fidelity=1` | 200; 1,817 one-minute points |

- Response: `{"history":[{"t": <epoch seconds>, "p": <price 0..1>}]}`. `Cache-Control: public, max-age=90`.
- So resolved markets can be backfilled at 1-minute resolution in windows of at most 14 days (the documented cap for the newer Data API endpoint is 15 days), back to at least April 2024.
- Documented retention is weaker than what is served today. For the Data API v2 price-history endpoint the docs say "The 3-hour and 12-hour series are permanent (back to 2022-11-18)" and "1-minute data at least 7 days, 5-minute at least 60, 30-minute at least 90." Treat today's deep 1-minute history as temporary.
- Backfill size estimate: about 1,500 moneyline markets, three to five requests each, so roughly 5,000 requests. At one request per second this takes under two hours and is far below the documented limits.

**Trades:** `GET https://data-api.polymarket.com/v2/trades?condition=<conditionId>&limit=<n>` returns `{data:[{side, token_id, size, price, timestamp, outcome, outcome_index, transaction_hash, ...}]}`. The v1 path returns HTTP 410 `"Data API v1 has been retired"`, and v2 rejects `market=` in favour of `condition=`.

**Timing quirk (important for closing lines).** Polymarket's `gameStartTime` for the 2026-05-16 card was 17:00Z. ESPN lists prelims at 21:00Z and the main card at 00:00Z; the headline price did not move until 02:41Z. So `gameStartTime` can be hours early and is the same for every bout on a card. In the per-card era, per-market `closedTime` values are sequential and track each bout's end (for example 19:51, 20:21, 20:40 ... 01:45 on 2025-03-22), which gives a usable upper bound for each bout's start.

**Thin books a week out** (UFC 335, snapshot 2026-12-05; script `compare_ufc335.py`):

| Bout (red side priced) | Book line (ufc.com) | Book no-vig (power) | Polymarket price | Polymarket bid / ask | Kalshi mid |
|---|---|---|---|---|---|
| Oliveira vs Lopes | -150 / +125 | 0.579 | 0.580 | 0.57 / 0.59 | 0.565 |
| Pereira vs Pavlovich | +160 / -190 | 0.362 | 0.370 | 0.36 / 0.38 | 0.375 |
| Moreno vs Johnson | -225 / +185 | 0.674 | 0.660 | 0.65 / 0.67 | 0.655 |
| Pinas vs Ewert | -1000 / +650 | 0.898 | 0.790 | 0.62 / 0.96 | 0.850 |
| Gutierrez vs Haddon | +265 / -330 | 0.248 | 0.310 | 0.22 / 0.40 | 0.265 |
| Conceição vs Rojas | -245 / +200 | 0.693 | 0.580 | 0.44 / 0.72 | n/a (name mismatch) |

The two headline bouts agree across all three venues within two points. Undercard Polymarket prices are just the midpoint of a wide, nearly empty book (volume $28 to $230) and must not be displayed or archived as a market probability without a spread or volume filter.

**Change detection (one week's evidence).** Adesanya vs Magomedov closed 50-50 at 2026-12-04 10:42Z; the Adesanya vs Kopylov event had been created at 2026-12-03 22:58Z; ESPN's article on the switch is stamped 2026-12-04 20:00Z. For UFC 335, Pinas vs Susurkaev closed 50-50 at 2026-12-04 11:06Z and Ewert vs Pinas was created 2026-12-05 18:58Z, after ESPN already listed it (11:53Z).

**Rate limits** (docs, re-read 2026-12-05, `https://docs.polymarket.com/quickstart/introduction/rate-limits`): Gamma general "4,000 req / 10s", `/events` "500 req / 10s", `/markets` "300 req / 10s"; CLOB general "9,000 req / 10s", price history "1,000 req / 10s"; Data API `/trades` "200 req / 10s" (v1 figure). "When you exceed the limit for any endpoint, requests are throttled (delayed/queued) rather than immediately rejected."

**Terms** (`https://polymarket.com/tos`, effective 2026-08-11):

- Prohibited: "Use any data mining tools, robots, crawlers, or similar data gathering and extraction tools to scrape" the site. This is about the website; use the APIs.
- API data is barred to a "Capital Market Client" (broker-dealers, hedge funds, proprietary trading firms and similar) and to market data distributors unless agreed in writing.
- Prohibited: "Sell, resell, sublicense, redistribute, or otherwise commercially exploit the Data to any Capital Market Client" or market data distributor.
- The general licence is "personal, limited, revocable, non-exclusive, non-sublicensable, non-transferable". There is no express grant to redisplay prices on a third-party site and no AI clause.
- Reading: API use by a small analytics site appears permitted; showing prices with a link back is common practice but not expressly licensed. Ask Polymarket for written confirmation before monetising.

### 3.4 The Odds API (not called; documentation only)

No key, so nothing was fetched from the API itself. Facts below are from the vendor's pages.

- **Sport key:** `mma_mixed_martial_arts`.
- **Live odds:** `GET https://api.the-odds-api.com/v4/sports/mma_mixed_martial_arts/odds?apiKey=&regions=us,eu&markets=h2h&oddsFormat=american`. Cost is markets × regions credits per call, independent of the number of events returned.
- **Historical:** `GET /v4/historical/sports/mma_mixed_martial_arts/odds?...&date=<ISO8601>`. Cost "10 x markets x regions" per snapshot. MMA history starts 2020-06-06; snapshots every 10 minutes, every 5 minutes from September 2022. Paid plans only.
- **Plans:** free 500 credits per month; $30 for 20K; $59 for 100K; $119 for 5M.
- **Markets for MMA:** fight winner, with "Limited coverage of total rounds". No method-of-victory.
- **Books:** US region includes DraftKings, FanDuel, BetMGM, BetRivers, Bovada, BetOnline; EU region includes Pinnacle and Betfair Exchange. Which books actually quote a given UFC card is unverified.
- **Update interval:** 60 s pre-match per the vendor.
- **Terms** (`https://the-odds-api.com/terms-and-conditions.html`, last updated 2026-08-31), re-read by me:
  - Permitted: "Displaying our data in a UI, website, or mobile app, including for commercial use".
  - Permitted: "Storing our data and retaining it indefinitely".
  - Permitted: "Using our data to train statistical and machine learning models".
  - Prohibited: "Do not resell, repackage, or redistribute our data as a standalone data product."
  - "Attribution to The Odds API is not required, but is always appreciated."
- **Backfill cost estimate (mine):** about 280 UFC events since June 2020. Three closing-time snapshots per event in two regions is 840 × 20 = 16,800 credits, inside one month of the $30 plan. Adding three earlier snapshots per event for opening and mid-week lines doubles it to about 33,600 credits, inside one month of the $59 plan.
- **Free-tier budget (mine):** one-region moneyline polling 16 times a day uses about 480 credits a month. That is enough for a snapshot every 3 hours, or every 6 hours with hourly polling on fight day.

### 3.5 Kalshi (verified reachable; terms prohibit our use)

- Base: `https://api.elections.kalshi.com/trade-api/v2`. No key needed for market data. Response headers showed `x-ratelimit-limit: 600`.
- Series `KXUFCFIGHT` ("UFC Fight"). Related series KXUFCMOV, KXUFCDISTANCE and KXUFCROUNDS were seen only in a search snippet.
- Open bouts: `GET /events?series_ticker=KXUFCFIGHT&status=open&with_nested_markets=true&limit=50`. Each event has two binary markets, one per fighter, with `yes_bid_dollars`, `yes_ask_dollars`, `last_price_dollars`, `volume_fp`, `open_interest_fp`, `yes_sub_title`, `rules_primary`, `rules_secondary`.
- Settled bouts: `status=settled&limit=200&cursor=...`. 849 events, earliest `KXUFCFIGHT-25MAY10SAIPRE` (UFC 315, 2025-05-10).
- Older markets are served from `/historical/...`: `GET /historical/markets?event_ticker=...`, and `GET /historical/markets/<ticker>/candlesticks?start_ts=&end_ts=&period_interval=1|60`. Both 1-minute and 60-minute candles returned for May 2025, with `price`, `yes_bid`, `yes_ask` OHLC, `volume`, `open_interest`. `GET /historical/cutoff` gives the boundary (`market_settled_ts` 2026-10-06 today). The live-path candlestick URL returns 404 for older markets.
- Settlement: draw or no contest pays $0.50 each side; cancellation or a delay over 48 hours resolves to "a fair price".
- Quirks: Kalshi uses legal names ("Alex Sandro Silva Pereira", "Roque Conceicao Moreira Junior"; "Pascall Saumani Milo" appears opposite Quentin Pasley where every other source lists Junior Tafa). Two open UFC 335 events (Hill vs Dyer, Veretennikov vs Humphrey) are not on the card in any other source.
- **Terms** (Developer Agreement v1.1, `https://kalshi-public-docs.s3.amazonaws.com/Kalshi-Developer-Agreement.pdf`): "Use of Kalshi APIs is expressly limited to facilitating a members own trading on the Exchange; all other usages are disallowed". Prohibited: "Collecting, caching, aggregating, or storing data or content accessed via the API except for purposes of facilitating your own trading on Kalshi. You may not share such data or content with third parties in any manner without prior written authorization from Kalshi."
- Verdict: do not ingest or display without written authorisation. If Kalshi prices are wanted, BALLDONTLIE lists Kalshi as one of its odds providers.

### 3.6 ESPN site and core APIs (verified reachable; terms prohibit our use)

- No official public API exists; the developer programme stopped issuing keys in 2014. These are the undocumented endpoints behind espn.com. `site.api.espn.com/robots.txt` returns 403.
- **Scoreboard:** `GET https://site.api.espn.com/apis/site/v2/sports/mma/ufc/scoreboard[?dates=YYYYMMDD]`. The date is the US Eastern calendar date (`20261212` returned UFC 335, whose main card is 2026-12-13T02:00Z).
  - `leagues[0].calendar[]`: the season's events with `label`, `startDate`, `endDate` (53 entries for 2026).
  - `events[].competitions[]`: one per bout, earliest bout first, with `id`, `date` (segment start), `type.abbreviation` (weight class), `format.regulation.periods` (3 or 5), `competitors[]` (`id`, `order`, `winner`, `athlete.displayName`, `records[0].summary`), `status.type.name`.
- **Core event:** `GET https://sports.core.api.espn.com/v2/sports/mma/leagues/ufc/events/<eventId>`; competition detail at `.../competitions/<compId>` adds `matchNumber` (1 = main event), `cardSegment.name` (`main`, `prelims1`, `prelims2`), `description` ("5 Rnd (5-5-5-5-5)") and `lastUpdated`. Result method is at `.../status` (`result.name`, `result.displayName`, `result.target`).
- **Odds:** `GET .../competitions/<compId>/odds` returns `items[]` with `provider.name`, `details`, and `homeAthleteOdds` / `awayAthleteOdds` each holding `moneyLine` plus `open`, `close`, `current` objects (`american`, `decimal`, `fraction`).
- **Future events:** `GET .../leagues/ufc/events?dates=2027&limit=50` returned 6 event references.
- **Odds retention is patchy (four spot checks):**

| Bout | Providers | Fields |
|---|---|---|
| UFC 239 main event (2019-07-06) | 9 (Bet365, Caesars, Westgate, Wynn, Unibet, Consensus ...) | `current` only |
| UFC 300 main event (2024-04-13) | 12 (Bet365, Caesars, ESPN BET, DraftKings, Unibet ...) | `open`, `close`, `current`; some `current` values are post-fight live prices |
| Allen vs Costa (2026-05-16) | 0 | Empty |
| Adesanya vs Kopylov (2026-12-05, finished) | 1 (DraftKings) | `open` -155, `close` -162 |

- **Terms** (Disney Terms of Use, updated 2024-05-24, `https://disneytermsofuse.com/english/`): users may not "access, monitor, copy or extract the Disney Products using a robot, spider, script, or other automated means"; the licence is "for your personal, noncommercial use only"; and it excludes use for "prompting, fine-tuning, training, testing, benchmarking or validation of any artificial intelligence or machine learning tool".
- Verdict: technically the best free structured schedule and odds source, and not permitted. Listed for completeness and as an owner decision.

### 3.7 UFC official: ufc.com and the live-event feed (verified reachable; terms prohibit our use)

- **Events list:** `GET https://www.ufc.com/events`. 16 `article.c-card-event--result` cards with `/event/<slug>` links (for example `/event/ufc-335`, `/event/ufc-fight-night-january-16-2027`). robots.txt sets `crawl-delay: 15`.
- **Event page:** `GET https://www.ufc.com/event/ufc-335`. Bouts are `.c-listing-fight[data-fmid]` inside `#main-card`, `#prelims-card`, `#early-prelims`. Names in `.c-listing-fight__corner-name--red|--blue`, weight class in `.c-listing-fight__class-text`, odds in `.c-listing-fight__odds-amount`, ranks in `.js-listing-fight__corner-rank`. Segment start times are `data-timestamp` attributes. The page embeds `"eventLiveStats":{"event_fmid":"1349",...}`.
- **Live feed:** `GET https://d29dxerjsp82wz.cloudfront.net/api/v3/event/live/<event_fmid>.json` returns `LiveEventDetail` with `EventId`, `Name`, `StartTime`, `Status`, `Location`, and `FightCard[]`:
  - `FightId`, `FightOrder` (1 = main event), `Status`, `CardSegment` (`Main`, `Prelims1`, `Prelims2`), `CardSegmentStartTime`, `WeightClass.Description`, `RuleSet.PossibleRounds`, `Accolades` (for example the BMF belt), `Referee`.
  - `Fighters[]`: `FighterId`, `Name`, `Corner`, `Record`, `DOB`, `Stance`, `Height`, `Reach`, `WeighIn` (null before weigh-ins), `Outcome`.
  - `Result`: `Method`, `EndingRound`, `EndingTime`, `FightScores`.
- **News RSS:** `GET https://www.ufc.com/rss/news` (30 items, short teasers).
- **Terms** (`https://www.ufc.com/terms`): "You may not use any "deep-link", "page-scrape", "robot", "spider" or other automatic device, program," to access the site; content "may not be used to construct any kind of database"; use is "for non-commercial, personal, entertainment use on a single computer only."
- **ufcstats.com:** `GET http://ufcstats.com/statistics/events/upcoming` returns a 2,978-byte page titled "Loading…" containing a SHA-256 proof-of-work script that posts to `/__c`. robots.txt says `Allow: /`, but the challenge is an anti-bot control, so I stopped. Applicable terms could not be read.

### 3.8 Wikipedia (verified)

- **Fetched:** `https://en.wikipedia.org/wiki/UFC_335` and `https://en.wikipedia.org/wiki/List_of_UFC_events` (page HTML, which robots.txt allows).
- **Event page:** infobox (date, venue, city); fight card `table.toccolours` with section header rows ("Main card", "Preliminary card", "Early preliminary card") and columns Weight class, fighter, "vs.", fighter, Method, Round, Time, Notes; a Background section with cited prose on title stakes, withdrawals and replacements; footer "last edited" timestamp.
- **Events list:** a "Scheduled events" table (9 rows today, through March 2027) and a "Past events" table (809 rows back to UFC 1) with Event, Date, Venue, Location.
- **Programmatic access:** robots.txt disallows `/w/` and `/api/` for generic crawlers, which covers the Action API and REST API paths. Wikimedia separately documents those APIs for bots under its User-Agent policy (identify the client with contact details; unidentified clients are limited to about 10 requests a minute, identified bots to about 200, per the 2026 rate-limit page). Options that avoid the ambiguity: fetch `/wiki/<Title>` HTML at low volume, use the database dumps, or use Wikimedia Enterprise (free tier reported as 50,000 on-demand requests a month).
- **Licence:** CC BY-SA 4.0. Attribute "through hyperlink (where possible) or URL to the page or pages that you are reusing"; adaptations must be shared under the same licence and marked as modified.
- **Reliability:** volunteer-edited. The UFC 335 page was edited at 18:58 UTC today and already had the Ewert replacement. Treat as a strong cross-check, not as the sole source.

### 3.9 BestFightOdds (three requests; no licence)

- robots.txt: `Allow: /`, `Disallow: /cnadm/`.
- Homepage (3.4 MB) lists upcoming events with columns for BetWay, FanDuel, DraftKings, BetMGM, Caesars, BetRivers, Polymarket and Kalshi, plus prop rows.
- Fighter pages (`/fighters/<name>-<id>`) hold a table with Matchup, Open, Closing range (low and high), Movement, Event, for every bout back to 2007.
- Terms (`https://www.bestfightodds.com/terms`) are a single disclaimer sentence; no API or data licence is offered, only an embeddable widget. Operator: Pacific Tide Media Inc.
- Verdict: the richest archive of opening and closing lines, and unlicensed. Email them about a data licence before building anything on it. The embeddable widget is the one sanctioned way to show their odds.

### 3.10 Other odds sites

- **OddsPortal** (`https://www.oddsportal.com/terms/`): "you are not permitted to use our content available on the Website by embedding, aggregating, scraping or recreating it without our express consent" and "You may not use the Website or our content for commercial purposes." Do not use.
- **Action Network:** terms page returned 403; search-snippet text prohibits robots and limits use to personal, non-commercial. Do not use.
- **FightOdds.io:** JavaScript-only; terms could not be read; `robots.txt` returns the app shell. Treat as unlicensed.
- **Tapology:** robots.txt blocks named AI crawlers (including `anthropic-ai`, `Claudebot`, `GPTBot`). Site terms (from search snippets, page returned 403) prohibit scraping. An official API exists with API terms that bar using data to train AI models and bar sending it to AI services that retain it, while carving out ordinary analytics and handicapping models; a public-facing plan allows "reasonable portions" in a value-adding product with attribution. Pricing not found.

### 3.11 News feeds (verified where stated)

| Feed | Result | Items | Body |
|---|---|---|---|
| `https://www.mmafighting.com/rss/index.xml` | 200, Atom | 10 | Full article text (median 2,289 characters) |
| `https://www.sherdog.com/rss/news.xml` | 200, RSS, `ttl` 60 | 50 | One-line description (median 107 characters) |
| `https://www.espn.com/espn/rss/mma/news` | 200, RSS, `ttl` 30 | 21 | Excerpt (median 141 characters) |
| `https://www.ufc.com/rss/news` | 200, RSS | 30 | Teaser (median 152 characters) |
| `https://mmajunkie.usatoday.com/feed` | 402 "Access Restricted" | n/a | n/a |

- Entry fields: Atom `title`, `link`, `published`, `updated`, `author`, `category`, `summary`, `content`; RSS `title`, `link`, `pubDate`, `guid`, `author`/`creator`, `category`, `description`.
- MMA Fighting and MMA Junkie both name AI crawlers in robots.txt (`anthropic-ai` on the former; `ClaudeBot`, `Claude-User`, `GPTBot` and others on the latter). That is a clear statement of intent even though a generic client is not named.
- ESPN's RSS terms allow displaying "the content that is provided in the feed" with a link to the full article and no added advertising.
- Sherdog (`https://www.sherdog.com/terms-of-use`): "you agree not to aggregate or collate any of the content available through the Service for use elsewhere."

**What can be used how (not legal advice)**

- Facts (who withdrew, who missed weight, results) are not copyrightable. Expression is.
- Lowest risk: store headline, link and timestamp; use them to trigger our own structured checks; show them as links with attribution.
- Not licensed by any outlet read: feeding full article text to an LLM, even for original summaries. Disney forbids it expressly; others forbid the automated collection that precedes it.
- Republishing article text or close paraphrase is infringement risk regardless of terms.
- Wikipedia text may be used as LLM context and quoted, with attribution and share-alike on adaptations.
- Reddit: robots.txt `Disallow: /`; secondary sources report that commercial and AI use require written approval.

---

## 4. Verified versus claimed

### Verified by direct fetch today

- UFC 335 card (10 bouts) from five sources: ESPN scoreboard, UFC live feed, ufc.com HTML, Wikipedia, Polymarket. All agree on the pairings.
- They disagree on details: Pinas vs Ewert is Middleweight on ESPN, the UFC feed and Polymarket, and Light Heavyweight on the ufc.com page and Wikipedia. Early-prelim start is 21:00Z on the UFC feed and Polymarket, and 22:00Z on ESPN and the ufc.com page.
- Polymarket: honest UA accepted; 869 closed and 47 open UFC-tagged events; coverage eras; 1-minute history for May 2026 and April 2024 markets; 14-day window limit; empty result for `interval=max` below 12 h fidelity; Data API v1 retired; `/markets` deprecation headers.
- Kalshi: 849 settled UFC fight events from 2025-05-10; 1-minute and hourly historical candles; legal-name and stale-listing quirks.
- ESPN: scoreboard, core event, competition, status and odds endpoints; patchy historical odds.
- ufcstats.com proof-of-work challenge; MMA Junkie HTTP 402; Mendeley download HTTP 502 (twice).
- Kaggle download without an account; licence string; all dataset statistics in sections 3.1 and 3.2; the de-vig comparison in section 5.
- BestFightOdds page structure and book list.
- RSS feed structure for MMA Fighting, Sherdog, ESPN, UFC.com.
- All robots.txt contents cited.

### Read from the provider's own pages (by me or a sub-agent), not exercised

- The Odds API pricing, history depth, credit costs, book lists, terms.
- Polymarket rate limits and ToS; Data API v2 retention figures.
- Kalshi Developer Agreement; Disney, UFC, Sherdog, OddsPortal terms; Wikimedia rate limits and Enterprise free tier.
- BALLDONTLIE tier contents and prices.

### Claimed or inferred, not verified

- Tapology and Action Network terms (search snippets only); Tapology API pricing.
- Reddit terms and limits (secondary sources).
- That the Kaggle odds are closing odds from BestFightOdds: stated by the author, consistent with one spot check, book unspecified.
- Which bookmakers The Odds API actually returns for a UFC card.
- Whether the UFC feed's `WeighIn` field is populated after weigh-ins (it is null today, a week out).
- Relative earliness of schedule sources. General knowledge says reporters and Tapology lead, Wikipedia follows within hours, and ufc.com and ESPN list later; I have one week of anecdote, not a measurement.
- My cost estimates for The Odds API backfill and free-tier polling.
- Mendeley dataset contents (file list seen: `ufc_2023_2026_closing_prices_vs_results.csv`, 93,533 bytes).

---

## 5. Converting odds to vig-free probabilities

### 5.1 Format conversion

- American to decimal: `d = 1 + a/100` if `a > 0`; `d = 1 + 100/|a|` if `a < 0`.
- Fractional `n/m` to decimal: `d = 1 + n/m`.
- Raw implied probability: `q = 1/d`. For American odds directly: `q = |a| / (|a| + 100)` for negative, `q = 100 / (a + 100)` for positive.
- Overround: `B = q1 + q2`; margin `= B - 1`. Typical UFC moneyline: 1.02 to 1.05.
- ESPN and some feeds use "EVEN" for +100; handle it.

### 5.2 De-vig methods for a two-way market

| Method | Formula | Behaviour |
|---|---|---|
| Proportional (multiplicative) | `p_i = q_i / B` | Removes margin in proportion to price; leaves longshots overpriced |
| Additive | `p_i = q_i - (B - 1)/2` | Equal margin per side |
| Shin | `p_i = [sqrt(z² + 4(1-z)·q_i²/B) - z] / (2(1-z))`, `z` solved so the `p_i` sum to 1 | Insider-trading model; **identical to additive when there are two outcomes** |
| Power | `p_i = q_i^k`, `k > 1` solved so `q1^k + q2^k = 1` | Shifts more margin onto the longshot; always inside 0 to 1 |
| Odds ratio | `p_i = q_i / (c + q_i - c·q_i)`, `c` solved so the `p_i` sum to 1 | Equal shift in log-odds; identical to a logit shift |

Worked examples (favourite's probability):

| Line | Proportional | Additive / Shin | Odds ratio | Power |
|---|---|---|---|---|
| -150 / +125 | 0.5745 | 0.5778 | 0.5779 | 0.5795 |
| -300 / +240 | 0.7183 | 0.7279 | 0.7285 | 0.7331 |
| -1000 / +650 | 0.8721 | 0.8879 | 0.8897 | 0.8977 |

### 5.3 Empirical comparison on UFC data

Script `data/scratch/odds/devig_compare.py`, Kaggle file, 6,890 fights with overround between 1.0 and 1.12. Confidence intervals are paired bootstrap (4,000 resamples) of the log-loss difference against proportional.

| Method | Log loss | Brier | Difference vs proportional (95% CI) | Calibration slope |
|---|---|---|---|---|
| Proportional | 0.60824 | 0.21046 | reference | 1.083 |
| Additive = Shin | 0.60762 | 0.21028 | -0.00063 (-0.00098 to -0.00027) | 1.038 |
| Odds ratio | 0.60757 | 0.21027 | -0.00067 (-0.00105 to -0.00028) | 1.035 |
| Power | 0.60736 | 0.21021 | -0.00089 (-0.00144 to -0.00032) | 1.014 |

- Shin and additive agreed to 1e-13 on every row, confirming the two-outcome equivalence numerically.
- The power method is best on both log loss and calibration slope (closest to 1). In the 0.80-plus favourite bucket, actual win rate is 0.878 against 0.839 proportional, 0.851 Shin, 0.858 power.
- The differences are small (under 0.001 nats) but consistently signed. They matter most for heavy favourites, where methods differ by up to 4 points.
- Caveat: this is one dataset with one unspecified price per side, and the method was chosen on the same data it is scored on. Re-test on multi-book data before treating it as settled.

### 5.4 Recommended practice

1. **Default to the power method** for two-way sportsbook moneylines. Keep proportional as a reported sensitivity check, since it is what most public comparisons use.
2. **Store raw prices, never only probabilities.** Keep book, timestamp, both sides, and the format received, so the method can be changed later.
3. **De-vig each book separately, then combine.** For a consensus, average the de-vigged probabilities in logit space or take the median. When a sharp book is available (Pinnacle), prefer it over an average of retail books.
4. **Exchanges and prediction markets are not de-vigged.** Use the midpoint of best bid and best ask for one outcome token. Require a maximum spread (suggest 0.04) and a minimum traded volume before calling it a market probability; otherwise flag it as illiquid. Polymarket's `outcomePrices` is not safe on its own (section 3.3).
5. **Define the closing line explicitly:** the last qualifying price strictly before the bout starts. Per-bout start times are not published in advance, so use the card-segment start from the schedule source as a conservative cut-off, and check the 1-minute series for an in-play jump. Do not trust Polymarket's `gameStartTime`.
6. **Match settlement rules across venues.** Draws and no contests are refunded at most sportsbooks, resolve 50-50 on Polymarket and pay $0.50 on Kalshi, so conditional-on-decision probabilities are comparable. Exclude draws, no contests and cancelled bouts from calibration and log-loss sets, and say so.
7. **Benchmark against the same fights.** Compare model and market log loss only on fights where both exist, by test year, with a paired bootstrap interval.
8. **Drop bad rows:** overround below 1.0 or above about 1.12, both sides negative beyond a pick'em, or a price that contradicts a second source by more than 0.10.

Background reading (from memory, not re-fetched today): Shin (1992, 1993) on insider-trading margins; Štrumbelj (2014), "On determining probability forecasts from betting odds", International Journal of Forecasting; Clarke, Kovalchik and Ingram (2017), "Adjusting bookmaker's odds to allow for overround"; the R package `implied` documentation for formulas.

---

## 6. Risks

| Risk | Detail | Mitigation |
|---|---|---|
| Terms exposure on the best free schedule sources | ESPN, ufc.com and the UFC feed prohibit automated and commercial use | Do not build on them without an owner decision; rely on BALLDONTLIE, Wikipedia, Polymarket and The Odds API |
| ufcstats.com is now challenge-gated | Affects the stats pipeline more than this one | See sibling document; do not solve the challenge programmatically |
| Polymarket history retention | Fine-grained history is served beyond the documented guarantee | Backfill immediately; archive every live poll |
| Polymarket endpoint churn | `/events` and `/markets` deprecated, Data API v1 retired, parameter renamed | Pin to `/events/pagination`, `/events/slug`, CLOB `/prices-history`, Data `/v2/trades`; alert on `deprecation` headers and on HTTP 410 |
| Polymarket redisplay not expressly licensed | Terms target professional entities, but grant only a personal licence | Link back; request written confirmation before monetising |
| Thin prediction-market books early in fight week | Midpoints up to 0.11 away from the sportsbook line on undercard bouts | Spread and volume gates; label illiquid markets |
| Wrong start times | Polymarket `gameStartTime` hours early; sources differ by an hour on segment starts | Take times from the schedule source; detect in-play moves |
| Historical baseline gaps | Kaggle file ends 2026-03-28; 218 fights missing odds in 2023 and 2024; book and timing undocumented | Fill from Polymarket; buy one month of The Odds API history for multi-book lines |
| Dataset provenance | Free datasets are compiled from sites that did not license them | Use for internal evaluation; do not redistribute; display only licensed or own-collected prices |
| Target leakage in third-party files | Kotliar columns keyed to winner and loser; Kaggle file has pre-computed features | Re-key to fighter A/B; use only identity, date, odds, outcome |
| Entity resolution | Kalshi legal names, Polymarket surnames and typos, diacritics, date offsets of a day | Build a fighter alias table keyed to a canonical ID; join on normalised names with a date tolerance; review mismatches manually |
| Single-maintainer sources | Kaggle file is one hobbyist; Wikipedia is volunteers | Snapshot and version everything; start our own archive now so we stop depending on them |
| News licensing | No outlet read permits LLM ingestion of article text; several block AI agents | Headlines and links only; Wikipedia for free text; budget for a licensed feed if editorial depth matters |
| Regulatory | Showing odds and market prices may trigger gambling-advertising rules in some jurisdictions | Outside this research; raise with the owner |

---

## Appendix: proof-of-concept artefacts

| What | Where |
|---|---|
| Request ledger (host, URL, status, bytes) | `data/scratch/odds/ledger.json` |
| Polite fetcher | `data/scratch/odds/pfetch.py` |
| UFC 335 card, ESPN | `data/samples/espn/scoreboard_20261212_ufc335.json`, `core_event_ufc335.json`, `core_odds_ufc335_main.json` |
| UFC 335 card, UFC | `data/samples/ufc_com/event_ufc-335.html`, `cloudfront_event_live_1349.json` |
| UFC 335 card, Wikipedia | `data/samples/wikipedia/UFC_335.html` |
| UFC 335 markets, Polymarket and Kalshi | `data/samples/polymarket/events_open_ufc.json`, `data/samples/kalshi/events_KXUFCFIGHT_open.json` |
| Resolved Polymarket market with history (Allen vs Costa, 2026-05-16) | `data/samples/polymarket/market_allen_costa_moneyline.json`, `hist_allen_max_f720.json`, `hist_allen_14d_f1.json`, `hist_allen_fightday_f1.json` |
| April 2024 Polymarket history | `data/samples/polymarket/hist_ufc300_gaethje_*.json` |
| Kalshi May 2025 candles | `data/samples/kalshi/hist_candles_25MAY10SAIPRE-SAI_*.json` |
| Analysis scripts | `data/scratch/odds/analyze_mdabbert.py`, `analyze_kotliar.py`, `devig_compare.py`, `compare_ufc335.py`, `parse_ufc_event.py`, `parse_wiki_event.py` |

Requests per host in this session (maximum 16): gamma-api.polymarket.com 16, api.elections.kalshi.com 14, clob.polymarket.com 12, sports.core.api.espn.com 10, site.api.espn.com 6, api.github.com 5, www.ufc.com 4, data.mendeley.com 4, all others 3 or fewer. The research sub-agents made additional low-volume page reads of terms and documentation pages.
