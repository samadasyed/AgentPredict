# AgentPredictMMA: competitive landscape and product strategy

Author: product/competitive research agent.
Scope: live-web survey of MMA data, odds, prediction and "AI picks" products, followed by positioning, feature, SEO, retention, monetization and design recommendations for a solo-operated, near-zero-cost product on one owned server.

## 0. Read this first

**The five findings that should change the plan**

1. **The live site is invisible to search.** `https://agentpredictmma.com/` returns an empty `<div id="root">` shell; `/robots.txt` and `/sitemap.xml` return the same 963-byte SPA HTML with a 200 status; a `site:` search returns zero pages (it returns agentmma.com instead). Nothing else matters until pages are server-rendered or statically generated.
2. **"Transparent AI UFC predictions" is no longer an empty niche.** In 2026 at least ten indie sites publish model probabilities, Elo ratings and some form of accuracy page (UFCalendar, Combat Edge, AgentMMA, mma-ai.net, HonestElo, roster.watch, next-fight.com, mmamodel.ai, MMA.SOCIAL, DRatings). Several were clearly built fast with AI tooling and ship programmatic matchup pages in multiple languages. Being "the transparent one" is table stakes, not a position.
3. **What nobody has is a record that can be independently verified.** Every accuracy page found is self-reported, none publishes immutable pre-fight timestamps, sample sizes are small or internally inconsistent, and the one site with a headline number far above the market (AgentMMA, 82.2%) shows no baseline and no probabilities. Verifiability, not transparency, is the open gap.
4. **Public models lose to the closing line, and the honest sites say so.** UFCalendar reports 65.3% for its model vs 70.0% for the closing favourite on 4,385 held-out UFC fights; DRatings' own table shows worse log loss than the sportsbooks; an open-source project reports market log loss 0.6015 vs model 0.6236. A product framed as "our AI beats the books" will be either dishonest or embarrassed. A product framed as "the scoreboard" cannot be embarrassed.
5. **The prediction-market angle is real and under-built.** Polymarket has been the official, exclusive prediction-market partner of UFC since November 2025 and its prices appear on broadcasts; Kalshi reportedly traded $52M on one UFC 328 fight. Yet nobody publishes a graded calibration study of prediction-market UFC prices, a cross-venue (Polymarket / Kalshi / de-vigged sportsbook) archive, or an independent audit of the new Elo-based Meta UFC Rankings. AgentPredictMMA already ingests Polymarket. That is the wedge.

**Recommended positioning**

> AgentPredictMMA is the public scoreboard for UFC forecasting: for every fight, a frozen model probability beside Polymarket, Kalshi and de-vigged sportsbook prices, graded after the bell, with the full ledger open to download.

**Method and limits of this research**

- Search tests were run through a web-search tool, not a logged-in Google SERP. Result lists show who is competing for a query, not exact rank positions. No keyword-volume tool was used; demand statements are inferred from who invests in a query pattern and should be validated in Search Console once pages exist.
- Sites that refused automated fetches: Tapology (403), BetMMA.tips (403), Action Network (403), Patreon (403), statsniper (403), Kalshi (429), Combat Edge (429 on every direct fetch; facts below come from search-result extracts of its own pages), UFCStats (bot challenge page), FightOdds.io (client-rendered shell). Statements about those sites are marked where they rest on search extracts or prior knowledge rather than a page read today.
- Traffic figures are third-party estimates (Similarweb, Semrush, Ahrefs) quoted from search extracts, from different months, and not comparable to each other.
- Nothing here is legal advice. Section 8 lists questions to put to a lawyer before taking gambling-adjacent money.

---

## 1. Where the product is today

From the screenshot (`docs/screenshots/before/home-desktop.png`) and the live HTML:

| Observation | Why it matters |
|---|---|
| One page, no navigation, no fighter/event/bout URLs | Nothing to index, link to, share or return to |
| Same fights rendered three times (live feed, fight card, markets grid) | Low information density dressed as a dashboard |
| Every delta reads `+0.0` / `+0.00%`; "AI predictions" panel is empty with count 0 | The two "live" features show nothing most of the week |
| Sparklines auto-scale the y-axis | One-point moves on thin markets look like cliffs; misleading |
| `63.0%`, `29.5%` to one decimal | False precision on prices that, for undercards, sit on almost no liquidity. Polymarket's own page showed about $45 traded on Phillips vs Ewing a week out |
| "Adesanya vs Kopylov, starting now, odds not yet listed" | Stale or unmatched event leaking into the UI |
| Stack: C++ engine, gRPC, Pinecone, Gemini, WebSockets, paid stats API | Real-time plumbing for data whose useful cadence is minutes to days; cost and complexity without user value |

BestFightOdds already shows Polymarket and Kalshi beside the sportsbooks, with line history, props, alerts and a widget (https://www.bestfightodds.com/). A Polymarket-only odds dashboard is a strict subset of an existing free product.

---

## 2. Competitive landscape

### 2.1 Summary map

| Tier | Who | What they own | Threat to the new positioning |
|---|---|---|---|
| Reference databases | UFCStats, Tapology, Sherdog, ESPN, UFC.com | Head-term fighter/event queries, records, official stats | Unbeatable on head terms; they are data sources and link targets, not rivals |
| Ratings | FightMatrix, Meta UFC Rankings (official), 6+ indie Elo sites | "rankings" queries | Ratings alone are a commodity |
| Odds | BestFightOdds, FightOdds.io, DraftKings Network, oddschecker | Odds comparison, line history | Own sportsbook odds; prediction-market archive is open |
| Pick media | Action Network, Covers, CBS/SportsLine, SI, Bleacher Report, RotoWire, Pickswise, Doc's | "UFC N predictions", main-event matchup queries in fight week | Dominant in fight week; absent early and on undercards |
| Indie model sites | UFCalendar, Combat Edge, AgentMMA, mma-ai.net, DRatings, HonestElo, roster.watch, next-fight.com, mmamodel.ai | Programmatic matchup pages, Elo, model probabilities | Direct competitors. UFCalendar is the one to study |
| Handicapper tracking | BetMMA.tips, CappersPicks-style leaderboards | Unit-profit records of human tipsters | Ageing; probability-scored grading is absent |
| Community | Tapology picks, Verdict MMA, MMA.SOCIAL, r/MMA, r/MMAbetting, Discords | Pick'em, scoring, discussion | Do not compete here; distribute here |
| Venues | Polymarket, Kalshi | The prices themselves | Thin, boilerplate content; a data source and a possible partner |

### 2.2 Reference databases

**UFCStats** (http://ufcstats.com). Official per-fight and per-round striking, grappling and control statistics, the raw material for nearly every model. No odds, no ratings, no predictions, no analysis, no API. Updated within days of events. No ads. Estimated around 1 to 2.5M visits a month (Semrush extract, late 2025). It now serves a "Checking your browser" challenge to automated fetches, which is a data-acquisition risk: budget for polite, cached, resumable scraping and an alternative source.

**Tapology** (https://www.tapology.com; fetch blocked, described from search extracts and prior knowledge). The broadest bout database including regional shows, fan-voted rankings, and community picks with accuracy-tiered leaderboards (https://tapology.com/promotion-predictions-leaderboards/2484). Similarweb global rank about #6,000 in early 2026, roughly 49% of traffic from organic search and 44% direct (Semrush extract), which indicates a habitual audience. Monetized by display ads. Weakness: community pick percentages are a popularity poll, never scored as probabilities; no model, no market history; busy ad-heavy pages.

**Sherdog** (https://www.sherdog.com). Fight Finder database, news, forums, "By the Numbers" and scouting-report editorial. About 4.6M to 6.2M monthly visits (Similarweb and Semrush extracts, 2025); Ahrefs estimates far more organic traffic than FightMatrix or UFCStats. Evolve Media ad network plus affiliate disclosure. Weakness: dated presentation, no quantitative forecasting.

**ESPN MMA** (https://www.espn.com/mma/fightcenter). Fight Center shows records, results, scorecards, and a stat sheet and a single unnamed pre-fight line for the main event only. No predictions, no undercard pre-fight stats, no line movement, no export. Ranks for "<fighter> stats" on domain authority alone.

**UFC.com** (https://www.ufc.com). Athlete pages with headline stats, "Significant Stats" editorial, and since June 22, 2026 the **Meta UFC Rankings**, an Elo-like model built with Meta that replaced the media panel (https://www.ufc.com/news/ufc-and-meta-unveil-meta-ufc-rankings, https://frontofficesports.com/article/ufc-leans-further-into-ai-usage-with-new-meta-rankings/). The launch had visible errors and drew criticism for specific placements. UFC claims the higher-ranked fighter wins 63.5% of top-15 matchups under the new system vs 53.4% under the media panel; **no independent audit was found**. This matters twice: "Elo" is now a mainstream MMA concept, and the official rankings are now a forecast that can be graded.

**MMA Decisions** (https://mmadecisions.com). Judges' scorecards, judge profiles, fan scorecards, "most disputed" lists. Fresh through the latest event. No visible ads. Owns its niche completely; do not rebuild it, link to it.

### 2.3 Ratings

**FightMatrix** (https://www.fightmatrix.com). Long-running computerized rankings across all of MMA, all-time and historical snapshots, lineal titles, record books. Around 1.2M organic visits a month by Ahrefs' estimate. Heavy casino and sweepstakes display ads. It has published on favourite win rates (https://www.fightmatrix.com/2024/04/19/how-often-do-favourites-win-in-mma/) but does not run a public forward-looking accuracy ledger.

**Indie Elo sites.** A search for "UFC elo rankings" returns Wikipedia, UFCalendar, two github.io pages, BJJMetrics (https://bjjmetrics.com/ufc/elo), Combat Edge, MMA.SOCIAL, a vercel.app site (https://ufcgoat.vercel.app/about), roster.watch and **HonestElo on a pages.dev subdomain** (https://honestelo-site.pages.dev/methodology). Two conclusions: zero-authority domains can appear for this query, and plain Elo is thoroughly commoditized. HonestElo is the most statistically thoughtful (inactivity decay, shrinkage for short records, bootstrap uncertainty, leaderboards sorted by a lower bound, an optional blend with the opening line) and still publishes no measured accuracy. It is a static build refreshed within 24 hours of each card and funded by a Buy Me a Coffee link.

### 2.4 Odds

**BestFightOdds** (https://www.bestfightodds.com). The reference odds board: multiple sportsbooks plus Polymarket and Kalshi columns, movement arrows, extensive props, archive, alerts, parlay builder, embeddable widget, sister boxing site. Monetized through tracked sportsbook and prediction-market links with bonus badges. Weakness: it is a board, not an analyst. No probabilities of its own, no de-vigged consensus, no grading of how accurate lines were.

**FightOdds.io** (https://fightodds.io). Client-rendered app (the fetch returned only a title). From prior knowledge: wider book coverage, line-history charts and fighter stat pages, used heavily by r/MMAbetting. Being a JavaScript shell, it is weak in search by construction.

**The Odds API** (https://the-odds-api.com). Relevant as a supplier: free tier of 500 credits a month, paid from $30 a month, historical odds on paid plans only. MMA coverage was not confirmed on the landing page; verify before depending on it.

### 2.5 Pick media

**Action Network, Covers, CBS Sports / SportsLine, SI, Bleacher Report, RotoWire, Pickswise, Doc's Sports, DraftKings Network, oddschecker, BettingPros.** Human-written "UFC N predictions, odds, picks" and "[A] vs [B] prediction, picks & odds" articles, published mostly inside fight week, several per day on fight day (Covers hub: https://www.covers.com/ufc). Monetized by sportsbook affiliate promos, promo-code pages and, for SportsLine and Action PRO, subscriptions. SportsLine advertises a simulation model "backtested on more than 500 fights from 2023-25" with a 6.1% ROI, reveals one pick, and gates the rest behind "JOIN NOW" (https://www.sportsline.com/insiders/ufc-fight-night-odds-picks-predictions-mma-model-reveals-projections-for-bautista-vs-oliveira-fight-card-for-saturday). Covers' footer is a good template for compliance language: age badges, 1-800-GAMBLER, "check your local laws".

Strengths: authority, speed in fight week, named writers. Weaknesses: picks are prose, not probabilities; nothing is graded afterwards; pages for past events rot; the test searches a week before UFC 335 returned their **UFC 334 and older** articles, because the new ones did not exist yet.

### 2.6 Indie model and "AI prediction" sites

| Site | What it actually shows | Track record published | Verifiable? | Monetization | Credibility read |
|---|---|---|---|---|---|
| **UFCalendar** https://www.ufcalendar.com | Calendar for 14 promotions; bout pages with model %, "Power Index" %, 14 to 18 book consensus, fan-pick %, line movement, striking/grappling breakdowns, career logs (about 5,000 words on the UFC 335 main event); pick'em, games, AI chat, app, Telegram bot, browser extension, 13 languages; REST API and MCP server | Accuracy page: 62.9% on 27,033 fights, Brier 0.232, calibration buckets. Per-event posts grading fans vs model vs closing line with Brier and log loss | Self-reported. No immutable timestamps. Bucket counts sum to more than the stated total; every bucket is under-confident yet the page says "well calibrated" | AdSense, sponsorship packages, API at $0 / $19 / $49 / $149 a month (https://www.ufcalendar.com/developers) | **Highest.** Named founder, admits losses to the line, real methodology. Claims 95,000+ monthly visitors and 325,000+ pageviews (https://www.ufcalendar.com/advertise) |
| **Combat Edge** https://combat-edge.com | Elo rankings, fighter pages with stats vs division average, compare pages for hypothetical bouts, event prediction pages "frozen before fight night", pick'em vs the model, news, newsletters | Tracker: 72 of 105 correct (69%), Brier 0.192 vs 0.218 for its Elo-only baseline (https://combat-edge.com/predictions/accuracy/) | Self-reported, n=105 | Display ads; Premium at $50 a year (no ads, CSV/JSON exports); separate commercial data licence | Good, small sample. Aggressive rate limiting |
| **AgentMMA** https://agentmma.com | News aggregation, matchup articles in 5+ languages, quiz game, pick'em, fantasy, fighter compare; the actual pick, "model score" and reasoning are **paywalled** | "281 / 342 winner picks correct (82.2%)" (https://agentmma.com/ai-results) | No. No probabilities, no timestamps, no market baseline, apparent duplicated rows, score bands that do not separate (50-59 and 60-69 both hit 79%). Earlier cached snapshots read 85.4% (170/199) | Monthly pass, "premium prediction room", third-party "looksmax" ad | **Low.** 82% over 342 fights is about five standard errors above the roughly 70% closing-favourite rate. Its own "MMA Lab" articles describe good practice the product does not follow |
| **mma-ai.net** https://www.mma-ai.net | Free per-fight pick, model probability, model-implied odds, Vegas odds, EV, hit/miss, SHAP-style charts | 71.03% accuracy, +6.29% historical ROI; many fights marked "no bet" | Partly. Event log is public but contains duplicated events; no calibration | Patreon | Medium. Sincere, selective-bet framing drew scepticism on r/algobetting |
| **DRatings** https://www.dratings.com/predictor/ufc-mma-predictions/ | Win probabilities beside sportsbook lines, "bet value" flags | Completed-fights table with log loss for DRatings and for the sportsbook; in the visible window the book's log loss was better | Self-reported, small visible window | Sportsbook reviews and referral pages, premium tier | Medium. Honest enough to show the book beating it |
| **next-fight.com** https://next-fight.com/en/pronostics/methode | Logistic regression on 20 feature gaps, schedule, compare, newsletter, Discord bot | 65.9% on 8,364 held-out fights, AUC 0.719, tiered by confidence | Backtest only; no Brier, no market comparison | "Advertise" link | Medium. Clear, modest methodology page |
| **mmamodel.ai** https://mmamodel.ai/dashboard/ | 5-model stacked ensemble, SHAP features, AI chat, capper pages, newsletter | "67.6% on held-out test data", no sample size | No | Donations, newsletter, capper marketplace | Low to medium |
| **roster.watch** https://roster.watch/predict/20261212.html | Static HTML site: Elo, win %, XGBoost "AI Judge" scorecards, visitor probability-entry contest scored by Brier | None for its own model | No | Patreon | Hobbyist and candid ("all attempts to improve the model have failed miserably"). Listed 85/15 on a fight the market has near 57/43 |
| **HonestElo** (see 2.3) | Uncertainty-aware Elo, compare tool | None | No | Buy Me a Coffee | Medium to high on method |
| **VerdiktAI**, **UFC FightIQ** (Patreon), **ProSchmoBets**, GitHub projects | Paid pick products and repos claiming 64 to 71% | Anecdote or self-report | No | Subscriptions | Low. One repo's author noted an earlier 70.3% figure was inflated by leakage (https://github.com/RugvedBane/UFC-Predictor) |

Also in the matchup-query results: gidstats.com (templated tale-of-the-tape pages, EN/ES; it showed the UFC 335 main event as "Cancelled Bout"), statsniper.com, champinon.info, mightytips.com, boxingnews.com/compare. These are scaled programmatic pages with little unique data. They are what a thin version of AgentPredictMMA would look like.

**What the indie tier teaches**

- Believable out-of-sample accuracy for winner picking is 63 to 68%. The closing favourite wins about 66 to 70% (UFCalendar; VegasInsider's 314-159 in 2021; https://agentmma.com/mma-lab/ufc-favorites-win-rate). Any claim above about 72% over hundreds of fights needs an explanation.
- Nobody anchors predictions in a way a sceptic can check. That is cheap to do and nobody has done it.
- Feature sprawl is the norm: chat, games, pick'em, fantasy, apps, bots, 13 languages. A solo operator cannot win a breadth race against UFCalendar and should not try.

### 2.7 Handicapper tracking

**BetMMA.tips** (https://www.betmma.tips; fetch blocked). From search extracts and prior knowledge: third-party tracking of MMA handicappers' picks in units and ROI, used by tipsters as proof when selling picks (for example the "Bad MMA Bets" Whop listing). Strength: the only MMA-specific long-run tipster ledger. Weaknesses: unit-profit accounting rather than probability scoring, dated design, records that mainly serve pick-sellers. The modern equivalent, "submit probabilities before the bell, get Brier-graded", exists only as roster.watch's small contest.

### 2.8 Community and scoring

**Verdict MMA** (https://verdictmma.com). Pick'em with leaderboards and leagues, community lists, forum, live fan scoring, a "Pro member" tier. **MMA.SOCIAL** (https://mma.social/rankings/how-it-works): Elo, fan ratings, polls, tier-list makers, daily games, free fantasy. Both need accounts, moderation and a critical mass of users. Neither produces calibrated forecasts.

### 2.9 Fantasy and DFS

RotoWire (optimizer, projections), FantasyLabs (projection model plus optimizer), 4for4, RotoBaller, Fantasy Alarm. Subscription-funded, tuned to DraftKings scoring. They need projected significant strikes, takedowns, control time and finish probability by round. That is a different modelling problem from win probability, with entrenched paid players and a small MMA audience. Not a year-one target.

### 2.10 The venues

**Polymarket.** Official and exclusive prediction-market partner of UFC and Zuffa Boxing since 2025-11-13, with a fan prediction scoreboard on broadcasts (https://www.ufc.com/news/tko-and-polymarket-announce-first-its-kind-sports-partnership). It now ships programmatic fighter pages such as https://polymarket.com/teams/ufc/kyler-phillips: record, markets, and boilerplate FAQ text about "team form" and "home vs. away" that does not fit a fighter. Those pages rank for undercard matchup queries on authority. Free public APIs for markets and price history.

**Kalshi.** UFC fight markets including method, round and distance; reported $52M on a single UFC 328 fight and $6.1M on UFC Freedom 250 (https://www.sportsbookreview.com/news/kalshi-sets-a-single-fight-trading-record-at-ufc-328-may-11-2026/). Has an SEO landing page at https://kalshi.com/ufc/predictions.

**Coverage of prediction-market UFC prices** is growing as content: SI has a prediction-markets section printing "Polymarket UFC prices for the full card", bettorsinsider.com runs "Polymarket vs sportsbooks" pieces, CBS runs Kalshi promo-code articles, and aggregators (coinstats.app, defirate.com) mirror prices. All of it is descriptive and promotional. A search for whether Polymarket UFC prices are well calibrated found a how-to tutorial and no results.

### 2.11 Where the audience gathers

| Place | Size (third-party figures) | Use |
|---|---|---|
| r/MMA | about 3.7M members | Strict self-promotion rules. Only original data studies land |
| r/MMAbetting | about 41K to 47K | Daily picks, model threads met with scepticism; the right audience for a graded ledger |
| r/algobetting, r/sportsbook | n/a | Method-literate critics; post methodology, expect hard questions |
| Sherdog forums (betting section, a 25+ page "MMA fight picker GPT" thread) | n/a | Long-tail discussion; evidence of appetite for model talk |
| "MMA Chat" Discord | about 100K listed | Play-money betting; low intent |
| X / MMA Twitter | n/a | Where UFCalendar and HonestElo post result cards; auto-generated share images matter |

No dedicated MMA-analytics subreddit or Discord of any size was found.

### 2.12 SERP tests

| Query | Who appeared | Read |
|---|---|---|
| "Charles Oliveira vs Diego Lopes prediction" (main event) | essentiallysports, mightytips, champinon.info, lowkickmma, AgentMMA (EN/PT/ES/FR), roster.watch, gidstats, Combat Edge compare, UFCalendar (compare and bout pages), boxingnews.com/compare | A week out, the field is indie programmatic pages and low-tier media. Big media arrive in fight week |
| "Kyler Phillips vs Ethyn Ewing prediction odds" (undercard) | AgentMMA (4 languages), Polymarket fighter page, Combat Edge, then **old Action Network / Covers / DK Network articles about other fights** | Undercard matchups are thinly contested: three relevant pages, then filler |
| "Brandon Moreno vs Charles Johnson prediction UFC 335" | news sites, AgentMMA, champinon.info, Combat Edge, gidstats, statsniper, boxingnews | Same pattern |
| "UFC 335 predictions" | Bleacher Report (UFC 334), Combat Edge, roster.watch, AgentMMA, Action Network (UFC 334, 332), BettingPros (334), CBS (older) | Early in the cycle, a static hobby site outranks last event's big-media articles. Being first with a real page works |
| "Diego Lopes stats" | soccer players only | Fighter names are ambiguous; pages need "UFC" in titles |
| "Charles Oliveira UFC stats ..." | CBS, ESPN, UFC.com, Sherdog, Topps, Combat Edge | Head terms belong to authority domains; Combat Edge shows an indie can appear |
| "UFC elo rankings" | Wikipedia, UFCalendar, github.io, BJJMetrics, Combat Edge, MMA.SOCIAL, vercel.app, pages.dev | Beatable, crowded, commoditized |
| "how often do UFC favorites win" | CMU student project, Sherdog, a github.io blog, UFCalendar, AgentMMA, mmahive, sportsbettingdime, FightMatrix | Evergreen data questions are winnable by small sites with real numbers |
| "are Polymarket UFC odds accurate" | bettorsinsider, dev.to, a tutorial, SI, coinstats | **No one has answered it with data** |
| "Meta UFC rankings accuracy" | UFC.com, CBS, Sherdog, a pages.dev blog | **No independent audit exists** |

---

## 3. Why visit, why choose it, why return weekly

**Who it is for**

1. Prediction-market and sports bettors who want to know what a fight's fair probability is and how much to trust each source of it.
2. Stats-minded fans who want ratings, matchup numbers and fighter histories without ads, account walls or mascots.
3. Modellers, writers and podcasters who need a citable number and a downloadable dataset.

**Why visit.** One page per fight answers "what are the chances, according to whom, and who has been right before?" with four numbers side by side: the frozen model probability, Polymarket, Kalshi, and a de-vigged sportsbook consensus, each with its time stamp and, for markets, its liquidity.

**Why choose it over the alternatives**

- Over BestFightOdds: it converts prices into comparable probabilities, keeps prediction-market history, and grades the markets.
- Over Action/Covers/CBS: probabilities instead of prose, published earlier, for every bout, and graded afterwards.
- Over AgentMMA, VerdiktAI, SportsLine: nothing is paywalled or blurred; the record can be checked by a stranger.
- Over UFCalendar and Combat Edge, the honest comparison: they are ahead on breadth and audience. The differentiators that are real and cheap are (a) a tamper-evident ledger, (b) prediction markets as first-class forecasters, (c) open data where they prohibit redistribution or charge for CSV, and (d) a calm, ad-free reading experience. If those four are not executed well there is no reason to choose this site.

**Why return weekly.** The UFC calendar supplies the loop; the product needs one new thing at each beat:

| Day | Reason to come back |
|---|---|
| Sunday / Monday | The report card: every forecaster graded on last night's card, running season scoreboard, biggest rating moves |
| Tuesday | New card's bout pages with frozen opening forecasts; "where the model and the market disagree most" list |
| Wednesday to Friday | Line and market movement log; weigh-in and late-replacement updates with the forecast re-issued and versioned |
| Saturday | Final pre-fight snapshot locked and hashed; live market prices during the card |

The emotional hook is the running contest between the model and the market. Readers return to see whether the model's disagreements paid off, including when they did not.

---

## 4. Underserved needs, tested against the evidence

| Need | Status today | Verdict |
|---|---|---|
| Calibrated probabilities with a public record | UFCalendar, Combat Edge, DRatings, next-fight, mma-ai all publish something | **Served, badly.** Gap is verifiability: no immutable timestamps, small or inconsistent samples, no confidence intervals |
| Model-vs-market tracking | UFCalendar per-event posts; DRatings log-loss column; mma-ai EV column | **Partly served.** No cumulative scoreboard with intervals, none including prediction markets |
| Calibration of the markets themselves | Sportsbook calibration studied academically; Polymarket/Kalshi UFC calibration unanswered | **Unserved.** Cheap to answer with archived prices |
| Audit of official Meta UFC Rankings | Only UFC's own 63.5% claim | **Unserved and newsworthy** |
| Independent Elo rankings | Eight or more sites plus the official one | **Saturated.** Needed as a model input and page type, not as the pitch |
| Ratings with uncertainty | HonestElo only | **Lightly served.** Worth doing properly (Glicko-style or Bayesian, intervals on every rating) |
| Style-matchup analytics | Templated sentences everywhere ("X has the edge in submissions") | **Unserved in rigorous form**, and hard: samples are small. Do it with shrinkage and visible sample sizes or not at all |
| Opposition-adjusted stats | None found. Sites compare to division average at best | **Unserved.** A real analytical differentiator: strikes absorbed relative to what opponents usually land, takedown defence against opponents' usual success rate |
| Historical odds archive | BestFightOdds archive; UFCalendar API history back to 2012 on paid plans; a $159 seven-book dataset on Whop | **Served for sportsbooks, unserved for prediction markets.** Self-collected Polymarket/Kalshi tick history compounds in value every week |
| Open data / API | UFCalendar API bans redistribution; Combat Edge licenses commercially; free Kaggle sets end 2020 to 2024 | **Unserved in open form.** A CC-licensed, weekly-updated release of own ratings, forecasts and market snapshots earns links and trust |
| Judges and scorecards | MMA Decisions; UFCalendar "Robbery Index" | Served. Skip |
| Probability-scored handicapper tracking | BetMMA.tips (units), roster.watch contest | Lightly served; needs accounts. Later |

---

## 5. Features ranked by value-to-cost

Assumptions: one operator, one owned server, static generation from a small relational store (SQLite or Postgres), batch jobs on timers, UFC only at launch.

| Rank | Feature | Why it earns its place | Build | Running cost |
|---|---|---|---|---|
| 1 | **Server-rendered site with stable URLs** for events, bouts, fighters, divisions; real `robots.txt` and `sitemap.xml` | Precondition for search, sharing and everything below | Medium | None |
| 2 | **Tamper-evident forecast ledger and public scoreboard.** Every forecast written append-only with model version and timestamp; daily hash committed to a public git repo; scoreboard of Brier, log loss, accuracy and calibration for model, Polymarket, Kalshi, de-vigged close and a naive baseline, with bootstrap intervals and sample sizes | The one thing no competitor has. Makes every other number on the site credible | Small | None |
| 3 | **Cross-venue market panel and archive per bout.** Polymarket, Kalshi and sportsbook consensus as probabilities on one fixed 0 to 100 axis, volume and spread shown, full history kept forever | Extends what already exists; unique archive; serves the prediction-market audience | Small to medium | Free APIs for the two venues; sportsbook consensus may need a paid feed or one or two scraped reference books |
| 4 | **Independent ratings with uncertainty** plus fighter rating-history charts and a standing "Meta UFC Rankings vs. ours vs. the market" audit page | Required model input; division pages target live queries; the audit is the most linkable asset available | Medium | None |
| 5 | **Bout pages with computed matchup analytics.** Opposition-adjusted rates, common opponents, how each fighter has done against this style, what moved the model's number (feature attribution), all with sample sizes | Makes pages non-thin with facts unique to this site | Medium to large | None |
| 6 | **Auto-generated weekly editorial from verified facts.** Monday report card and Tuesday card preview; language model writes around a fact table and every number is checked against the database before publish | Fresh content on the UFC cadence at about 50 events a year, 12 to 14 bouts each | Medium | Cents per event with a small hosted model, zero with a local one |
| 7 | **No-account retention kit.** Atom feeds, ICS calendar, weekly email, auto-generated share images | Converts search visits into habit; trivial to run | Small | Email at roughly $0.10 per thousand via SES, or a free tier |
| 8 | **Open data and a read-only JSON endpoint; embeddable "model vs market" widget** | Backlinks, citations, goodwill from the modelling community; seeds the long-term data business | Small | Bandwidth only if files are static |

Sequencing: 1 and 2 first, in that order, because the ledger only gains value with elapsed time; every week it is not running is a week of track record lost. Then 3, 4, 7, then 5, 6, 8.

### Traps

| Commonly suggested | Why it is a trap here |
|---|---|
| Conversational AI chat | Per-query cost, abuse surface, hallucination risk on a site whose asset is accuracy. UFCalendar, AgentMMA and mmamodel.ai already have one. No evidence it retains anyone |
| Paywalled or blurred picks | Destroys the trust and search value the strategy depends on. Converts only with an audience that does not exist yet |
| Marketing ROI, units or "beat the books" | The evidence says public models lose to the close. Variance will humiliate any ROI claim within a season; it also invites regulatory attention |
| Covering PFL, ONE, RIZIN, boxing at launch | UFCalendar covers 14 promotions and 27,000 fights. Non-UFC data is sparse and dirty. Depth on UFC beats breadth |
| Accounts, pick'em, fantasy, forums, games | Cold-start problem, moderation, auth and privacy overhead. Tapology, Verdict, MMA.SOCIAL and UFCalendar own this |
| Machine-translating pages into ten languages | Multiplies thin pages and maintenance; a scaled-content risk on a new domain. Revisit after English pages rank |
| News aggregation | Commodity, copyright exposure, and no differentiation |
| Live round-by-round stats and live scoring | Needs a paid feed; Verdict and ESPN do it; value is concentrated in five hours a week |
| Mobile app, Telegram bot, browser extension | Distribution surfaces for an audience not yet acquired |
| Method/round prop models early | Sparse outcomes, hard calibration, small demand. Add after the win model has a year of ledger |
| "AI explains why the odds moved" (the current feature) | Mostly unfalsifiable narrative, silent most of the week. Replace with a factual movement log: size, time, volume, and a link to a verified cause when one exists |
| Scraping other models to rank them | Terms-of-service and goodwill risk. Grade only public forecasts that are permissibly usable: markets, official rankings, simple public baselines |
| Real-time streaming architecture | Minutes-level polling into static pages serves every use case above at a fraction of the cost and failure modes |

---

## 6. SEO strategy

### 6.1 What Google's rules mean here

Google's spam policy defines scaled content abuse as generating many pages "for the primary purpose of manipulating search rankings" without adding value, "no matter how it's created" (https://developers.google.com/search/docs/essentials/spam-policies). Automation is allowed; valueless automation is not. Every programmatic page must carry data that exists nowhere else.

### 6.2 Page types, in priority order

| Page type | Query patterns | Competition | Why this site can win |
|---|---|---|---|
| **Bout page** `/fights/<event>/<a>-vs-<b>` | "A vs B prediction", "A vs B odds", "A vs B stats", "A vs B polymarket" | Weak a week or more out and on undercards; strong on main events in fight week | Publish the day the bout is announced. After the fight the same URL becomes result plus graded forecasts, so it accrues links instead of rotting |
| **Event page** `/events/ufc-335` | "UFC 335 predictions", "UFC 335 odds", "fight card", "start time" | Big media in fight week; last event's articles before that | One permanent URL per event, updated through the week, with the full forecast table |
| **Report card** `/events/ufc-335/report-card` | "UFC 335 results", "predictions graded", "biggest upsets" | UFCalendar blog only | Generated within hours; unique scoring |
| **Ratings and audit** `/ratings`, `/ratings/lightweight`, `/research/meta-rankings-audit` | "UFC elo rankings", "UFC lightweight rankings elo", "Meta UFC rankings accuracy" | Hobby sites; no audit exists | Uncertainty-aware ratings plus the only independent audit |
| **Evergreen data studies** `/research/...` | "how often do UFC favorites win", "UFC underdog win rate by weight class", "are Polymarket UFC odds accurate", "does reach matter in UFC", "UFC short-notice replacement record", "southpaw advantage UFC", "UFC age curve" | Student projects, github.io posts, one-off blog articles | Auto-refreshing numbers with charts and downloadable data; the linkable assets that build domain authority |
| **Fighter page** `/fighters/<slug>` | "X UFC stats" (hard), "X elo rating", "X odds history", "X next fight odds", "X record vs southpaws" (long tail) | ESPN, UFC.com, Sherdog, Tapology on head terms | Skip the head term; win the long tail with rating history, closing-price history and forecast-vs-result for every fight |
| **Scoreboard and methodology** `/track-record`, `/methodology` | "UFC prediction model accuracy", "best UFC prediction model" | Self-reported pages | The verifiable one; supports every other page's credibility |
| **Glossary** (a few pages, written well) | "de-vig odds", "Brier score sports betting", "closing line value MMA" | Betting-education sites | Low priority; internal-link support |

Do not create: hypothetical A-vs-B pages for every fighter pair (Combat Edge and boxingnews.com do; it is the definition of scaled content), tag pages, thin "odds for X" duplicates of the bout page, or city/"how to watch" pages.

### 6.3 What keeps programmatic pages from being thin

- **Unique computed data on every page**: own rating with interval, own frozen forecast, own market archive, opposition-adjusted metrics, feature attribution. If a page has none of these, it should not be indexed.
- **Text only where the facts differ.** No boilerplate FAQ blocks, no sentences that would read the same with the names swapped. A generated paragraph must cite at least three bout-specific facts drawn from the database.
- **Index thresholds.** `noindex` fighters with fewer than two recorded UFC bouts, bouts not yet confirmed, and cancelled bouts after a redirect window.
- **One canonical URL per entity for life.** Slugs never change; cancelled or rescheduled bouts keep the URL and state.
- **Visible freshness.** "As of" time on each data block; accurate `lastmod` in sitemaps; a short changelog on bout pages when a forecast is re-issued.
- **Named accountability.** An about page with the operator's name, a methodology page, model version numbers, a corrections policy. UFCalendar's about page is the benchmark.
- **Internal link graph.** Event to bouts to fighters to past bouts to division ratings and back. Small sites rank on topical completeness.
- **Speed.** Static HTML, no client-side data fetch for primary content, images optional. Most competitors are heavy.

### 6.4 Structured data worth adding

| Type | Where | Notes |
|---|---|---|
| `SportsEvent` (an `Event` subtype) | Event page; each bout as a `subEvent` with `superEvent` back-reference | `name`, `startDate` with timezone, `location` with `PostalAddress`, `eventStatus` (use `EventCancelled` / `EventRescheduled` and `previousStartDate`), `competitor` as `Person`, `organizer`. Google's Event documentation requires name, startDate and location, one event per URL, publicly attendable events (https://developers.google.com/search/docs/appearance/structured-data/event) |
| `Person` | Fighter page | `name`, `alternateName`, `birthDate`, `nationality`, `height`, `weight`, `sameAs` to Wikipedia, Wikidata, UFC.com, Sherdog. Disambiguates names like "Diego Lopes" |
| `BreadcrumbList` | Everywhere | Cheap, reliably shown |
| `Dataset` with `DataDownload` | Open-data pages | Eligible for Google Dataset Search; states licence |
| `Article` with `author`, `datePublished`, `dateModified` | Previews, report cards, studies | Use a real author entity |
| `ItemList` | Ratings tables | Helps list understanding |
| `Organization`, `WebSite` | Home | Baseline |

Avoid: `FAQPage` (Google restricted FAQ rich results to a narrow set of authoritative sites in 2023; indie sites stuffing FAQ blocks gain nothing), and any `Review` / `AggregateRating` markup on forecasts, which would be a misuse.

### 6.5 Cadence

| When | Publish or update |
|---|---|
| Bout announced (weeks out) | Create bout page with ratings, stats, first forecast flagged "early"; add to event page and sitemap |
| Monday after an event | Report card; ratings update; scoreboard; rating-movers list |
| Tuesday | Card preview; "largest model-market disagreements"; email digest |
| Wednesday to Thursday | Market movement notes on bout pages |
| Friday | Weigh-in results, misses and replacements; re-issued forecasts |
| Saturday before first bout | Final forecasts locked; ledger hash published |
| Monthly | Refresh one evergreen study; publish a calibration update |
| Quarterly | Model changelog and a plain-language "what we got wrong" note |

### 6.6 Expectations

UFCalendar, with 14 promotions, 13 languages, apps and an API, reports about 95,000 monthly visitors. A UFC-only English site should plan on low thousands of monthly visits in the first six months and low tens of thousands in a good first year. Links will come from data studies and the Meta audit, not from bout pages. Validate every demand assumption in Search Console after 60 days and prune page types that earn no impressions.

---

## 7. Retention without accounts

| Mechanic | Detail | Cost |
|---|---|---|
| **Weekly email** | One issue, Tuesday: last card's scoreboard in five lines, this card's three largest disagreements, one chart. Double opt-in, one-click unsubscribe | Self-hosted list manager plus a transactional sender at about $0.10 per thousand, or a free tier while small |
| **Atom/RSS feeds** | Site-wide, per division, per fighter, and a "forecast changes" feed | None |
| **ICS calendar feeds** | All events; main cards only; per fighter. Event description carries the forecast link. This is UFCalendar's core product; it is cheap to match for UFC only | None |
| **Weekly track-record permalink** | `/track-record/2026-w50`, immutable, shareable; the page people cite in arguments | None |
| **Share images** | Auto-rendered Open Graph image per bout and per report card with the four probabilities; makes links self-explanatory on X, Reddit, Discord | CPU seconds |
| **Local follows** | "Follow" fighters stored in `localStorage`; home page reorders; a personal ICS/RSS URL generated from the list encoded in the query string | None |
| **Broadcast channels** | Auto-post locked forecasts and report cards to one X/Bluesky account and a Discord webhook. Broadcast only; no community management | None |
| **Stable weekly rhythm** | Same pages at the same times each week. Predictability is itself a retention feature | None |

Skip web push: permission prompts cheapen the product and yields are poor.

---

## 8. Monetization and legal care

### 8.1 Paths ordered by feasibility

| # | Path | Evidence and realism | Care needed |
|---|---|---|---|
| 1 | **Donations** (tip jar, sponsors link) | HonestElo, roster.watch, mmamodel.ai and mma-ai.net all rely on it. Expect coffee money | None beyond tax |
| 2 | **Paid convenience data**: bulk CSV/Parquet history, higher API limits, commercial licence; core site and recent data free | Price anchors exist: Combat Edge Premium $50 a year; UFCalendar API $19 / $49 / $149 a month; a seven-book odds dataset at $159. Near-zero marginal cost. Buyers are few (modellers, DFS players, creators) but they pay | Clear licence text; do not resell third-party data you have no right to redistribute |
| 3 | **Prediction-market referrals** | Polymarket runs a public partner programme and a referral scheme; Kalshi runs an in-house one and tightened promotion rules in February 2026 (https://www.theblock.co/news/business/2026-02-24-kalshi-removes-x-affiliate-badges-after-policy-shift-tightens-promotion-rules-390983). Fits the audience. Rates quoted by vendors ($50 to $300 CPA) are unverified | Legal status of sports event contracts is contested state by state; terms change quickly; disclosures mandatory |
| 4 | **Site or newsletter sponsorship** | UFCalendar sells "presented by" and fight-week takeovers. Needs roughly 5,000+ subscribers or 50,000+ monthly visits to be worth a sponsor's time | Label as sponsored; keep sponsors out of forecast content |
| 5 | **Sportsbook affiliates** | Largest pool of money in the niche; funds Action, Covers, BestFightOdds, DRatings | Several US states require affiliate/vendor registration even for flat-fee deals and heavier licensing for revenue share (New Jersey, Pennsylvania, Michigan, Colorado among them; Massachusetts restricted revenue share). Fees and paperwork can exceed early income. Geo-target links |
| 6 | **Display ads** | UFCalendar and Combat Edge run them; FightMatrix is covered in casino ads. Low RPM, and it erodes the calm, credible feel that is part of the positioning | Ad-network gambling-content policies; consent requirements. Defer; if used, one unobtrusive slot |
| 7 | **Paid pro tier** (divergence alerts, personal tracking) | Only after 12+ months of ledger | Do not gate forecasts or the record |

Not recommended at any stage: selling picks, tipster marketplaces, or "premium prediction rooms".

Financial honesty: for the first year this is an asset-building project (track record, archive, domain authority), not an income source. Path 2 is the only one whose economics improve automatically as the data ages.

### 8.2 Legal and regulatory checklist

- **Affiliate disclosure.** FTC Endorsement Guides require clear and conspicuous disclosure close to the link, not only in a footer. Mark links `rel="sponsored nofollow"`. Keep a public "how this site makes money" page.
- **State affiliate rules.** Before the first sportsbook deal, check registration requirements for each state targeted (see https://www.igbaffiliate.com/en/articles/regulation-compliance/the-licence-lowdown-which-us-states-are-worth-it-for-affiliates). Prefer flat-fee deals; revenue share triggers deeper vetting.
- **Prediction markets.** Availability differs by jurisdiction and by entity (US-regulated vs international Polymarket). Do not publish access workarounds. State plainly that prices are shown as information.
- **Responsible-gambling language.** Age notice (21+ in most US states, 18+ elsewhere), 1-800-GAMBLER and a non-US resource, "information, not betting advice", no guaranteed-outcome wording, nothing aimed at minors. Covers' footer is a workable model.
- **Other jurisdictions.** If UK or Australian traffic is monetized, only licensed operators may be promoted and advertising codes apply. Simplest policy: geo-restrict commercial links to places that have been checked and show none elsewhere.
- **Forecast claims.** Present probabilities as estimates with stated uncertainty. Publish losses. Never present backtests as live results; label each clearly.
- **Trademarks and likeness.** Use "UFC" nominatively, carry a non-affiliation notice, use no UFC logos. Do not use fighter photos without a licence; text-and-data pages or correctly attributed Creative Commons images only.
- **Data sourcing.** Fight facts are not copyrightable in the US, but site terms and database rights elsewhere still apply. Respect `robots.txt`, rate-limit, cache, and identify the crawler generically. UFCStats now challenges bots; keep a fallback. Read the Polymarket and Kalshi API terms before redistributing raw price history; redistributing derived aggregates is safer.
- **Email and privacy.** Double opt-in, working unsubscribe, a postal address in each email (CAN-SPAM), a short privacy policy. Use cookie-less self-hosted analytics to avoid consent banners.
- **Generated text.** Disclose that previews are machine-written from the site's data and name who is accountable for corrections.

---

## 9. Longer-term: the data layer as the product

The durable assets are the things that cannot be backfilled by a newcomer:

1. **The forecast ledger.** A multi-year, hash-anchored record of model, market and official-ranking forecasts for every UFC fight. After two seasons it is a citable benchmark for anyone publishing an MMA model.
2. **The prediction-market archive.** Fine-grained Polymarket and Kalshi UFC price and volume history joined to outcomes and to sportsbook closes. Quants, researchers and journalists have no clean source for this today.
3. **Clean, joined entities.** Fighter, bout and event identifiers reconciled across UFCStats, the venues and the sportsbooks. Tedious to build, valuable to everyone who models.

Products that follow, in order of plausibility:

| Product | Shape | Comment |
|---|---|---|
| **Open core dataset** | Weekly CC BY release of ratings, forecasts, graded results on GitHub / Hugging Face / Kaggle | Marketing and credibility; do first |
| **Embeddable widgets** | Script-free iframe or image: "model vs market" for a bout, a fighter's rating chart, the season scoreboard | Each embed is a backlink; BestFightOdds proves writers use widgets |
| **API and bulk history** | Free recent data and low limits; paid full history and commercial use | The priced market exists; undercut on openness rather than price |
| **MCP server / agent-readable endpoints** | Thin wrapper over the API | UFCalendar already ships one; cheap to match later, not a differentiator |
| **Newsletter** | The weekly email, later a paid research edition | Sponsor-ready at a few thousand subscribers |
| **"Forecast benchmark" for third parties** | Anyone submits probabilities before the lock; scored on the same ledger | The modern BetMMA.tips. Needs accounts and anti-abuse, so not before year two |
| **B2B data licensing** | Media outlets citing "AgentPredict probability" on previews | Realistic only after the brand is known for being right about its own errors |

---

## 10. Design-inspiration scan

References: Baseball Savant (https://baseballsavant.mlb.com), FBref and Sports Reference (https://fbref.com), Opta Analyst (https://theanalyst.com), the archived FiveThirtyEight forecasts (https://projects.fivethirtyeight.com), Understat (https://understat.com), The Athletic (https://www.nytimes.com/athletic/), Polymarket (https://polymarket.com), and the product typography of Linear and Stripe. Observations are from familiarity with these products, not a fresh audit today.

**What makes them feel credible**

| Product | The transferable idea |
|---|---|
| Baseball Savant | One visual grammar repeated everywhere: percentile bars on a diverging red-to-blue scale. Learn it once, read every page |
| FBref | Dense tables are the interface. Small type, tight rows, sortable columns, glossary on hover, per-table "share and export". Trust comes from showing everything |
| FiveThirtyEight forecasts | Probability in plain language, uncertainty drawn rather than hidden, a "how this works" link beside every model output, and past forecasts left online |
| Opta Analyst / The Athletic | Editorial restraint: one chart per point, direct labels, a sentence that states the takeaway |
| Understat | A single derived metric made tangible through timelines and small multiples |
| Polymarket | One large price, one simple line, volume beside it. Nothing decorative |
| Linear / Stripe | A narrow type scale, hairline rules, tabular numerals, near-monochrome palette with one accent |

**Principles to adopt**

*Typography*
- One sans-serif family for interface and prose; enable tabular lining numerals everywhere numbers align.
- Four or five sizes total. Table body 13 to 14px, prose 16px, one large size reserved for the headline probability.
- Right-align numbers, left-align names. Units and definitions in the column header, not repeated in cells.
- Monospace only for hashes, IDs and timestamps.

*Density*
- Tables for things that are compared; cards only for a single featured item. A full 13-bout card should fit on one desktop screen as a table.
- Each fact appears once per page. The current home page shows each fight three times.
- Separate groups with space and hairlines, not boxes inside boxes.

*Colour*
- Neutral ground (light by default, a true dark theme as an option), one accent for interaction.
- Colour encodes data only. Use the sport's own red-corner / blue-corner convention for the two fighters, consistently, and never green/red for "good/bad" on a two-sided probability.
- Encode magnitude with length or position first, hue second. Check every palette for colour-blind safety.
- Grey out any value resting on a small sample.

*Charts*
- Probability axes are always 0 to 100%. No auto-scaled sparklines.
- Market prices as step lines with volume beneath; annotate weigh-ins, replacements and forecast re-issues on the time axis.
- Label series directly on the chart; legends only when unavoidable.
- Draw uncertainty: intervals on ratings, bands on forecasts, bin counts on calibration plots with the diagonal shown.
- Prefer small multiples to overlaid lines.

*Tables*
- Sticky header and first column; sortable; a visible "download CSV" on every table.
- Inline percentile or probability bars inside cells in place of separate charts.
- Sample size is a column, not a footnote.
- Hairline row rules or zebra striping, not both.

*Mobile*
- Tables stay tables: horizontal scroll with a frozen first column and a deliberately chosen set of priority columns.
- No information reachable only by hover.
- Charts legible at 360px wide; tap to reveal exact values.
- Static HTML first; the page is readable before any script runs.

*Credibility cues*
- "As of" time and source on every data block; methodology link beside every model number; model version shown.
- Misses displayed with the same weight as hits.
- Whole-percent probabilities, with a plain-language gloss ("about 3 in 5").
- No mascots, stock imagery, countdown gimmicks, blurred content or "AI" badges. State once that text is machine-written and by what process.

---

## 11. Risks and open questions

| Risk | Mitigation |
|---|---|
| UFCalendar or Combat Edge add hash-anchored ledgers and prediction-market grading | They can. Lead time and openness are the only moat; start the ledger immediately |
| The model is embarrassingly worse than the market | Expected and survivable under scoreboard framing. Publish a market-blended forecast as a separate, clearly labelled entry |
| Data source loss (UFCStats bot wall, API term changes) | Store raw snapshots; keep two sources per fact type; never depend on a paid feed for core pages |
| Sportsbook consensus costs money | Start with prediction markets plus one or two reference books; add consensus when a paid data tier funds it |
| Regulatory shift on prediction markets | Prices-as-information is defensible; keep referral revenue optional |
| Undercard prediction-market prices are illiquid | Show volume and spread; exclude or down-weight thin markets in grading and say so |
| Thin-content classification | Index thresholds, unique data per page, no pair-permutation pages, one language |

Questions this research could not settle and that need first-party data: actual search volume for bout-level queries; Tapology's and BetMMA.tips' current feature sets (fetch blocked); exact Polymarket and Kalshi referral terms; redistribution terms for venue price history; whether The Odds API covers MMA on the free tier.

---

## 12. Source index

Indie model and ratings sites
- UFCalendar: https://www.ufcalendar.com · accuracy https://www.ufcalendar.com/elo/accuracy · API https://www.ufcalendar.com/developers · audience https://www.ufcalendar.com/advertise · about https://www.ufcalendar.com/about · graded post https://www.ufcalendar.com/blog/ufc-333-predictions-graded-fans-model-odds · bout page https://www.ufcalendar.com/events/ufc-335-2026-12-13/charles-oliveira-vs-diego-lopes
- Combat Edge: https://combat-edge.com/predictions/accuracy/ · https://combat-edge.com/premium/ · https://combat-edge.com/data-licensing/ · https://combat-edge.com/event/ufc-335-oliveira-vs-lopes-5303/predictions/
- AgentMMA: https://agentmma.com · https://agentmma.com/ai-results · https://agentmma.com/mma-lab/ai-ufc-prediction-model · https://agentmma.com/articles/2661-6606-charles-oliveira-vs-diego-lopes
- mma-ai.net: https://www.mma-ai.net/
- DRatings: https://www.dratings.com/predictor/ufc-mma-predictions/
- next-fight.com: https://next-fight.com/en/pronostics/methode
- mmamodel.ai: https://mmamodel.ai/dashboard/
- HonestElo: https://honestelo-site.pages.dev/methodology
- roster.watch: https://roster.watch/predict/20261212.html · https://www.roster.watch/aijudge.html
- MMA.SOCIAL: https://mma.social/rankings/how-it-works
- VerdiktAI: https://fazier.com/launches/verdiktai
- gidstats: https://gidstats.com/events/ufc_335-2026-12-13/charles_oliveira_vs_diego_lopes.html

Incumbents and media
- BestFightOdds https://www.bestfightodds.com/ · FightOdds.io https://fightodds.io/ · FightMatrix https://www.fightmatrix.com/ · MMA Decisions https://mmadecisions.com/ · Verdict MMA https://verdictmma.com/ · Sherdog Fight Finder https://www.sherdog.com/stats/fightfinder · ESPN https://www.espn.com/mma/fightcenter · Covers https://www.covers.com/ufc · SportsLine (URL in 2.5) · Tapology leaderboards https://tapology.com/promotion-predictions-leaderboards/2484

UFC, Meta rankings, venues
- https://www.ufc.com/news/ufc-and-meta-unveil-meta-ufc-rankings · https://frontofficesports.com/article/ufc-leans-further-into-ai-usage-with-new-meta-rankings/ · https://www.cbssports.com/ufc/news/ufc-fighter-rankings-system-new-model-how-it-works/
- https://www.ufc.com/news/tko-and-polymarket-announce-first-its-kind-sports-partnership · https://polymarket.com/teams/ufc/kyler-phillips · https://kalshi.com/ufc/predictions · https://www.sportsbookreview.com/news/kalshi-sets-a-single-fight-trading-record-at-ufc-328-may-11-2026/

Traffic, community, data, policy
- https://www.similarweb.com/website/tapology.com/competitors · https://ahrefs.com/websites/sherdog.com/competitors · https://thehiveindex.com/communities/r-mmabetting/ · https://discord.com/servers/mma-chat-402316379786706945
- https://the-odds-api.com/ · https://whop.com/oliviersportsdata/ufc-opening-closing-odds-7-books-props-fight-stats-2018-2026/ · https://github.com/RugvedBane/UFC-Predictor
- https://developers.google.com/search/docs/essentials/spam-policies · https://developers.google.com/search/docs/appearance/structured-data/event
- https://www.igbaffiliate.com/en/articles/regulation-compliance/the-licence-lowdown-which-us-states-are-worth-it-for-affiliates · https://www.theblock.co/news/business/2026-02-24-kalshi-removes-x-affiliate-badges-after-policy-shift-tightens-promotion-rules-390983
