# Data sources

Distilled from `docs/research/data-sources-fight-data.md` and
`docs/research/data-sources-odds-schedule-news.md` (both researched
2026-12-05), which hold the evidence, quoted terms and sample files. This page
is the decision record. Prices and terms are as read on that date. None of it
is legal advice.

## Current position

Every site that publishes rich UFC data first-hand either blocks automated
readers or forbids them in its terms: ufcstats.com (the origin of all UFC
strike and takedown statistics) now sits behind a JavaScript "proof-of-work"
wall (a puzzle a browser must solve before the page loads), and ufc.com, ESPN,
Sherdog, Tapology and MMA Decisions prohibit scraping or reuse. Our policy is
not to break terms of use and not to get around anti-bot controls, so we use
none of them. Today the v2 database is built from five sources: a third-party
CSV copy of ufcstats data for history, Wikipedia for the schedule and
results, a third-party mirror for the statistics of new fights, Polymarket
for live market prices, and a Kaggle file for historical sportsbook odds.
Nothing is paid for. The only free supply of statistics is other people's
copies of the walled site's figures; the owner accepted that for a free
site on 2026-12-06, to be looked at again before anyone is charged.

## Every source considered

"Terms" is our reading of whether the source's licence or terms allow our use:
**permitted**, **prohibited**, or **unclear**. "Available" means permitted but
not yet scheduled.

### Fights, fighters, results, statistics, rankings

| Source | Provides | Cost | Terms | Decision |
|---|---|---|---|---|
| Greco1899 `scrape_ufc_stats` CSVs (GitHub) | UFC fights 1994-03-11 to 2026-11-21 with per-round stats; no UFC 1; fighters identified by name only | $0 | Unclear: repository is GPL-3.0, but the data is a scrape of ufcstats.com | **In use**, development bootstrap only; ongoing use needs owner decision |
| fight-canon-db (GitHub release) | 374,492 professional fights from 1963; 9,031 UFC fights, 9,009 with per-round stats; per-round judges' scorecards; stable IDs | $0 | Unclear: MIT covers its code and compilation only; its scraper solves the ufcstats wall and reads MMA Decisions against that site's robots.txt | **In use** for statistics of new bouts and fighter measurements, through its per-event JSON files (D-014). The full database is on disk and not loaded |
| English Wikipedia | Every UFC event, cards, winner/method/round/time, replacements with citations; no stats, no referee | $0 | Permitted: CC BY-SA 4.0, commercial use allowed with attribution and share-alike | **In use** |
| Wikidata | Fighter identity links to other sites' IDs, date of birth, citizenship, birthplace (4,805 MMA fighters) | $0 | Permitted: CC0 (no conditions) | Planned |
| ufcstats.com | Origin of UFC per-round statistics | $0 | Prohibited: anti-bot wall; its terms link to ufc.com's, which ban robots | Rejected |
| UFC live-stats JSON (the feed behind ufc.com) | Richest stats available, official per-round scorecards, weigh-in weights | $0 | Prohibited: ufc.com terms ban automated access; no technical barrier | Rejected unless UFC gives permission or the owner accepts the terms risk |
| ufc.com pages | Roster, event cards, current rankings | $0 | Prohibited: terms ban robots and database building | Rejected |
| Sherdog | Most complete worldwide fight records | $0 | Prohibited: terms ban aggregating its content for use elsewhere | Rejected |
| Tapology | Worldwide and regional records; earliest bout announcements | Site $0; official API price not found | Prohibited for the site (robots.txt bars AI crawlers by name; terms seen only in search snippets). API terms not verified | Rejected (site); API not pursued |
| MMA Decisions | Per-round, per-judge scorecards from 1997 | $0 | Prohibited: robots.txt disallows all unlisted bots | Rejected |
| ESPN site and undocumented APIs | Cards, bout order, records, results, some odds | $0 | Prohibited: Disney terms ban automated, commercial and AI use | Rejected |
| FightMatrix | Its own computed worldwide rankings | $0 web; API price not public | Unclear: terms silent, robots.txt allows all | Rejected: we compute our own ratings |
| Nevada commission (NSAC) result PDFs | Official results, scores, judges, referee, weights; Nevada cards only | $0 | Permitted: public record | Available (possible verifier) |
| ABC official registry | Official records | Fee schedule, not public | Prohibited: login, members only | Rejected |
| Kaggle `jerzyszocik/ufc-rankings-history` | Official UFC rankings, 546 snapshots since 2013-02-04 | $0 | Permitted: CC0 | On disk, not loaded; available |
| Other Kaggle / Hugging Face UFC datasets | Older copies of ufcstats data | $0 | Mixed open licences | Rejected: stale, or samples that advertise paid APIs |
| BALLDONTLIE MMA API | Free: events, fighters. $9.99: plus fights, rankings. $39.99: plus per-fight stat totals and odds. No per-round stats at any tier | $0 / $9.99 / $39.99 per month | Permitted: vendor licence allows commercial use and keeping data after cancelling; no reselling as an API; no clearance of third-party rights | **Needs owner decision** |
| Sportradar UFC API | Official licensed feed | Quote only; a third-party estimate of EUR 1,300 to 4,990+ per month, not verified | Permitted if paid | Rejected (cost) |
| Other paid APIs (SportsDataIO, API-Sports, FighterAPI, UFCalendar, Oanor) | Various | Quote-based, or about $19 to $149 per month; none verified first-hand | Not verified | Not pursued |
| Apify "UFC Stats" / "Sherdog" scrapers | Pay-per-result scraping | Pay per result | Prohibited: outsourced scraping of the same restricted sites | Rejected |

### Odds and prediction markets

A "moneyline" is the price on who wins the fight.

| Source | Provides | Cost | Terms | Decision |
|---|---|---|---|---|
| Kaggle `mdabbert/ultimate-ufc-dataset` | One moneyline per side for 7,177 UFC fights, 2010-03-21 to 2026-03-28 (6,924 with both prices); bookmaker not stated | $0 | Permitted: CC BY 4.0 on the compilation; the author says the odds came from bestfightodds.com, which did not license them | **In use** (being loaded by the modelling work) |
| `iankotliar/UFC_Final` | 12 bookmakers including Pinnacle, 4,702 fights, 2008-01 to 2020-03 | $0 | Unclear: no licence | On disk; internal cross-check only, never shown or redistributed |
| `jansen88/ufc-data` | Favourite/underdog odds 2014-11 to 2023-09 | $0 | Unclear: no licence | Rejected: adds nothing |
| Polymarket API | Prices for every UFC bout since about 2025-03 and main cards since 2024-04; full price history | $0 | Permitted for API use by a non-professional entity; showing prices on a third-party site is not expressly licensed | **In use** |
| The Odds API | Sportsbook moneylines from US, UK, EU and Australian books including Pinnacle; history from 2020-06-06 on paid plans | Free 500 credits/month; monthly plans at $30, $59, $119 | Permitted: commercial display, indefinite storage and model training; no resale as a data product | Planned (see `COSTS.md`) |
| Kalshi API | Prices for every UFC bout since 2025-05-10 | $0 | Prohibited: API data limited to the member's own trading; no storing or sharing | Rejected without written authorisation |
| BestFightOdds | Opening and closing lines back to 2007 | $0 | Unclear: one-sentence terms, no data licence, no API | Rejected unless they grant a licence |
| OddsPortal | Many books, years of history | $0 | Prohibited: scraping and commercial use banned | Rejected |
| Action Network, FightOdds.io | Odds from many books | Free / freemium | Not verified: terms pages could not be read | Rejected |
| Olivier Sports Data | 7 books, opening and closing, 2018-01 to 2026-06 | $159 one-off | Permitted for a single commercial user; vendor unverified | Not pursued |
| Mendeley dataset `5mygfmbjsj` | Closing prices 2023 to 2026 | $0 | Permitted: CC BY 4.0 | Available; download failed twice with a server error, contents unverified |

### News and context

| Source | Provides | Cost | Terms | Decision |
|---|---|---|---|---|
| Wikipedia article text | Fighter and event prose | $0 | Permitted: CC BY-SA 4.0 | Planned (fighter record tables) |
| RSS feeds: MMA Fighting, Sherdog, ESPN, UFC.com | Headlines and excerpts | $0 | Prohibited or unread: every outlet's terms that could be read ban automated collection, so only headline, link and time are safe; ESPN bans AI use outright | Not in use (the product excludes news aggregation) |
| MMA Junkie, Bloody Elbow feeds | Nothing (HTTP 402 "Access Restricted") | n/a | Not usable | Rejected |
| Reddit r/MMA | Discussion | n/a | Prohibited: robots.txt disallows everything; commercial and AI use need written approval | Rejected |

## What we use today

All fetching goes through one component, `agentpredict.fetch.Fetcher`, which
obeys each site's robots.txt (the file where a site says what automated
readers may fetch), sends an honest User-Agent naming this project, spaces
requests out, caches, and records where every document came from.

1. **Historical fights and per-round statistics: the Greco1899 CSV files**, a
   copy on disk at `data/external/greco1899_scrape_ufc_stats/`, loaded with
   `ap ingest-csv` (9,013 fights, through 2026-11-21). We fetch nothing from
   ufcstats.com and decided not to solve its wall. Statistics for later
   fights come from a mirror: see "Statistics for new fights" below.
2. **Schedule, cards, replacements, cancellations and results: English
   Wikipedia**, read by `agentpredict.ingest.schedule_sync`
   (`ap sync-schedule`). It reads the ordinary article pages, which
   Wikipedia's robots.txt allows.
3. **Live market prices: Polymarket's public Gamma API**, archived by
   `agentpredict.markets.archive` (`ap sync-markets`). Every poll is kept. A
   quote counts as "the market's probability" only if the gap between the best
   buy and sell offers (the spread) is at most 0.04 **and** at least $1,000
   has traded; anything else is stored but flagged as indicative.
4. **Historical sportsbook moneylines: the Kaggle mdabbert file**
   `data/external/kaggle_mdabbert_ultimate_ufc/ufc-master.csv`, being loaded
   by the modelling work. It is the market baseline a model must beat: market
   log loss 0.608 and favourite win rate 66.6% over 2010 to March 2026.

Also on disk but not loaded: fight-canon-db, the Kotliar and jansen88 odds
files, and the Kaggle rankings history.

## Statistics for new fights (decided 2026-12-06)

History up to 2026-11-21 came from the bootstrap file. The owner chose a
third-party mirror for everything after it (`DECISIONS.md` D-014). The
three options that were on the table:

| | 1. Third-party mirrors (**chosen**) | 2. Clean-only | 3. Pay BALLDONTLIE |
|---|---|---|---|
| Sources | Greco1899 CSVs and/or fight-canon-db | Wikipedia + Wikidata (+ Nevada PDFs as a check) | BALLDONTLIE API |
| Cash cost | $0 | $0 | $9.99 or $39.99 per month |
| Per-round stats | Yes | **No** | **No**: one row per fighter per fight |
| Per-fight stat totals | Yes | **No** | Only at $39.99 ("GOAT") |
| Terms position | We never touch the walled site, but we consume data collected by someone who did | Clean | Clear vendor licence; vendor does not clear third-party rights |
| Main risk | Supply: either mirror can stop at any time | Model and site lose all strike and takedown data for new fights | Historical depth is not stated and could not be tested without a paid key |

**How it runs.** `ap sync-stats` (`agentpredict.ingest.stats_sync`), once an
hour inside the refresh pass:

- It reads fight-canon-db's published JSON files (`db.fightcanon.com/v1/`),
  one small file per card, through the same polite fetcher as everything
  else. It does not download the 185 MB database.
- It asks only about cards from the last 21 days (the counts arrive late and
  are corrected for about three weeks), older cards of the past year that
  still lack statistics, and the last card of a booked fighter whose
  measurements are missing.
- A booked fighter with no bout of ours behind them cannot be reached
  through a card, and the mirror lists no card before it happens. For those
  the pass reads the mirror's name search (one small file per name prefix)
  and takes a fighter only when exactly one person in the mirror carries
  every word of the name, the UFC's own statistics site already lists that
  person, neither id is held by another fighter of ours, and their last
  bout anywhere is under three years old. Anyone not taken is listed in the
  pass's report with the reason. Measured 2026-12-07: all 11 booked
  newcomers found, none ambiguous.
- It never creates a bout, an event or a fighter. Wikipedia owns the
  schedule and results; the mirror adds per-round statistics, the referee,
  and a fighter's birth date, height, reach and stance where we have none.
  A disagreement about a result or a birth date goes to
  `data_discrepancies`.
- Statistics are accepted only when both fighters have a row for every
  round the bout lasted. The mirror rebuilds while cards are in progress
  and can publish a bout with its early rounds only.
- `fight_stat_sources` records which source and which raw document supplied
  each bout's statistics, so one supplier's rows can be found and removed.

**Limits.** The mirror is ten weeks old with one maintainer; if it stops,
the pass reports the bouts still waiting and nothing else breaks. A
newcomer's link rests on a name plus the checks above rather than on a card
both sources agree on; each one is recorded as `matched_by = 'name_search'`
in `fighter_xref` so they can be listed and undone. Greco1899 had not refreshed
since 2026-11-22 when this was written; it remains the second supply of the
same figures if it resumes. **The licensing position must be looked at
again before the site charges anyone** (D-014).

## Attribution and licence obligations on the site

| Source | What we must do |
|---|---|
| Wikipedia (CC BY-SA 4.0) | Credit Wikipedia with a link to the page used, on every page that uses its content. Text adapted from it (bout notes, method detail, prose) must be offered under the same licence and marked as modified, so keep those fields separable. Bare facts are not copyrightable, but credit anyway. |
| Wikipedia (access etiquette) | Wikimedia asks automated readers to identify themselves with contact details. Our User-Agent points to `agentpredictmma.com/about`, so that page must exist at cutover. |
| Kaggle mdabbert (CC BY 4.0) | Credit the dataset and its author. Use it for evaluation; do not redistribute the file. The report advises displaying only licensed or self-collected prices, because the compiler's own sources did not license the odds. |
| Greco1899 (GPL-3.0) | The report's advice was to use these files for verification only and not redistribute them: distributing a derived dataset would bring GPL share-alike terms with it. This bears on the planned open-data export. |
| Third-party scraped data generally | Store facts, keep provenance so any source can be purged on request, and do not republish the raw data or offer it as an API. |
| Polymarket | Use the API, never scrape the website. Link back to the market. Get written confirmation before earning money from pages that show its prices. Never supply the data to trading firms or data distributors. |
| Kotliar odds file (no licence) | Never display or redistribute. |
| Wikidata, Kaggle rankings (CC0) | Nothing required. |
| The Odds API, BALLDONTLIE (if adopted) | No attribution required by The Odds API. Neither may be resold as a data feed. |

## Known data-quality issues and how the pipeline handles them

| Issue | Handling |
|---|---|
| Sources spell names differently (diacritics, name order, extra given names, transliteration); nine UFC names belong to two different people | `ingest.identity` matches in tiers, strictest first: exact, reordered, subset, fuzzy. Loose tiers only consider recently active fighters near the bout's weight class; the fuzzy tier must be unique. Every link is stored and auditable. The report's advice is to join on source IDs, never names; the CSV bootstrap cannot, which is one reason it is not the long-term source. |
| Two sources disagree on a fact | The first source to describe a fighter, event or bout owns it; others fill gaps. Conflicts are written to the `data_discrepancies` table for review, never resolved silently. |
| Greco CSVs: UFC 1 missing, 25 fights duplicated under renamed events, 21 fights with empty stats, many missing reach and birth dates | Loader reports dropped fights, ambiguous names, placeholder fighters and skipped stats rather than hiding them. About 50 bouts involve fighters disambiguated by a weight heuristic. |
| Before 2010-03-21 ufcstats usually lists the winner first | Bouts first seen with a result are stored in name order, so listing order cannot reveal the winner. |
| "Career average" figures in any source are as of today | Never used as historical inputs; recomputed from per-fight rows dated before each fight. |
| Wikipedia pages can be blanked or vandalised | A card that is empty or loses more than half its bouts in one pass cancels nothing and is reported instead. |
| Polymarket thin books: a week out, undercard offers were up to 0.34 apart with $28 to $230 traded | The spread and volume rule above (`markets.quality`). |
| Polymarket `gameStartTime` can be hours early and is identical for every bout on a card | Stored but not trusted. Markets are matched to bouts by fighter names within a day either side. It must not be used to define the closing price. |
| Cancelled, drawn and no-contest bouts settle "50-50" on Polymarket | Recorded as a split resolution, not a result. They must be excluded when grading forecasts (grading job not yet built). |
| Kaggle odds: about 240 rows lack a price (218 in 2023 and 2024), file ends 2026-03-28, 26 rows have an implausible bookmaker margin, dates can be a day off, and its ready-made fighter features may leak future information | Take only names, date, odds and outcome; drop the implausible rows; match with a one-to-two-day tolerance. These are the report's rules; the loader is still being written. |
| ufcstats revises statistics for about three weeks after an event | `ap sync-stats` re-reads every card of the last 21 days and replaces a bout's statistics when they change. Cards loaded from the bootstrap file before that window are a single reading; the differences the report found were 1 to 7 seconds of control time in four fights. |
| The statistics mirror rebuilds during cards and can publish a bout with only its early rounds | Statistics are taken only when both fighters have every round the bout lasted; otherwise the bout waits for the next reading. |
| Birth dates differ between sources for about 9% of fighters | The first source's value is kept and the conflict goes to `data_discrepancies`. |

## Planned and later sources

| Source | Why | Status |
|---|---|---|
| Polymarket 1-minute price history backfill | Covers everything after the Kaggle file ends (March 2026) and part of its 2024 gap (main-card bouts from April 2024). Polymarket's documentation promises 1-minute data for at least 7 days only, yet it currently serves it back to April 2024, so it should be archived before it is thinned. The report estimates about 5,000 requests, under two hours. | Later; time-sensitive |
| Wikipedia fighter record tables | Pre-UFC records for each fighter | Later |
| Wikidata crosswalk | Stable identity links, birth dates and citizenship. The report matched 73% of UFC fighters, using Sherdog IDs held in fight-canon-db; our own match rate is not measured | Later |
| The Odds API | Licensed sportsbook lines to show beside Polymarket, and multi-bookmaker history. The free tier allows about 16 polls a day by the report's estimate; history is paid. Never called so far; needs an account. | Later; see `COSTS.md` |
