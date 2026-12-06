# Fight, fighter and event data: where it comes from and how we should acquire it

Research date: 2026-12-05 (server local; 2026-12-06 UTC). Scope: fighters, bios, events, bout results, per-fight and per-round statistics, judges' scorecards, rankings. Odds, prediction markets, schedules and news are covered in a sibling document and are out of scope here.

This is engineering research, not legal advice. Where the report says a source is "off-limits", it means off-limits under the owner's stated policy (no ToS violations, no anti-bot bypass), which is stricter than what US law might allow.

Artifacts produced by this research:

| What | Path |
|---|---|
| Raw samples (robots.txt, terms pages, HTML, JSON, PDF) | `data/samples/<source>/` |
| Bootstrap database (fight-canon-db release `db-2026-12-05-1931`, 185 MB SQLite) | `data/external/fight_canon_db/canon.db` |
| Greco1899 CSV dataset (shallow clone at commit `35c0f22`, 2026-11-22) | `data/external/greco1899_scrape_ufc_stats/` |
| UFC rankings history 2013-2026 (Kaggle, CC0) | `data/external/kaggle_jerzyszocik_ufc_rankings_history/UFC_rankings_history.csv` |
| Scripts (polite fetcher, profilers, cross-checks, Wikipedia parser) and request log | `data/scratch/datasrc/` (`pfetch_log.tsv` is the full request log) |

---

## 1. Executive recommendation

### The three findings that shape everything

1. **ufcstats.com is now behind an anti-bot wall.** Every page, including the home page, returns a "Checking your browser…" JavaScript proof-of-work challenge to a non-browser client (verified from this host, 2026-12-05). Wayback Machine captures show the real page on 2026-05-11 and the wall on 2026-06-10, so it appeared around May-June 2026 and has been intermittent since (one real capture on 2026-09-22). The site footer links its Terms of Use to `https://ufc.com/terms`, which bans robots outright. Under our policy, direct scraping of ufcstats.com is off-limits. I did not solve the challenge.
2. **Every other first-party or aggregator site with rich data also prohibits what we would need to do.** ufc.com (ToS bans robots), Sherdog (ToS bans aggregating its content for use elsewhere), MMA Decisions (`robots.txt`: `Disallow: /` for unlisted bots), Tapology (disallows AI crawlers by name), ESPN (same), the ABC's official registry (login-gated).
3. **We do not need to scrape any of them.** A maintained, MIT-licensed open database (fight-canon-db) already merges UFC Stats, Sherdog, PFL, Oktagon, MMA Decisions and BestFightOdds into one SQLite file with stable IDs, rebuilt daily and published as a GitHub release. It is on disk now. Wikipedia (CC BY-SA) and Wikidata (CC0) independently cover results and identity with clean licences and real APIs, and matched it 22 of 22 on the fights I compared.

### Strategy

Build our own canonical store with our own stable IDs, a source-alias table per entity, and per-field provenance. Keep every raw payload we ingest, forever. Feed it from several sources with explicit roles:

| Role | Source | What it supplies | Cadence |
|---|---|---|---|
| **Primary: bootstrap and ongoing stats** | fight-canon-db GitHub releases (MIT) | 374,492 pro fights from 1963; 9,031 UFC fights, 9,009 with per-round stats; per-round judges' scorecards; source ID crosswalk | One-time load, then one file download per day or after each event; diff into our DB; archive every release we ingest |
| **Secondary: independent results and event metadata** | Wikipedia via MediaWiki API (CC BY-SA 4.0) | Winner, method with detail, round, time, scorecard totals, card segment, title notes, bonuses, venue, attendance, gate | Poll event pages on event day and the following days (16 batched requests cover all ~800 UFC events) |
| **Identity and bio crosswalk** | Wikidata SPARQL (CC0) | QID to Sherdog / UFC / Tapology / ESPN IDs, DOB, citizenship, birthplace, sex | Weekly full pull (one query) |
| **Verification** | Greco1899 CSVs (independent parser of the same origin); NSAC official result PDFs (Nevada cards); Wikipedia-vs-primary diff | Discrepancy queue: any disagreement on winner, method, round, time, scores is flagged for review | On every ingest |
| **Rankings** | Kaggle `jerzyszocik/ufc-rankings-history` (CC0), 546 snapshots since 2013-02-04 | Official UFC rankings history | Weekly |
| **Paid insurance (not a subscription)** | BALLDONTLIE | Per-fight stat totals, fights, rankings with an explicit commercial licence and retention right | Only if the open upstream dies: one month of GOAT ($39.99) for a full pull, or ALL-STAR ($9.99/mo) for fights and rankings |
| **Derived by us** | Our own DB | Records as of each fight, career rates, streaks, layoffs, age at fight, Elo/Glicko, style metrics, our own rankings | Recomputed on ingest |

One further source exists and is the best technically, but I am **not** recommending it without an explicit owner decision: UFC's own live-stats JSON on CloudFront (section 3.2). It has no auth, no robots.txt and no challenge, it matched ufcstats exactly on 264 of 264 compared values, and it carries data nobody else publishes (control time by position, strikes by position and target, per-round official scorecards, official weigh-in weights). It is served to ufc.com's own pages, and ufc.com's ToS forbids automated access to the site's content. That is a contractual restriction, not a technical one. It is the natural fallback if the owner decides to accept that risk or obtains permission.

### Honest caveat on the primary source

fight-canon-db's licence covers its code and compilation; it cannot grant rights over upstream sites, and its own scraper solves the ufcstats proof-of-work wall and reads MMA Decisions despite that site's robots.txt. We would be consuming published facts from a third party, not accessing those sites ourselves, and sports facts are not copyrightable in the US. The practical risk is supply, not liability: the project is ten weeks old (created 2026-09-27, 5 stars, one maintainer) and can be cut off by a harder wall or a takedown at any time. That is why the plan snapshots it, verifies it against independent sources, and names fallbacks. If the owner considers consuming third-party scrapes to be inside the "no ToS violation" line, the clean-only alternative is Wikipedia + Wikidata + NSAC for results and identity, plus BALLDONTLIE GOAT for stat totals; that alternative has no per-round stats.

---

## 2. Comparison table

Legend for "Our access": OK = usable within our policy; ToS = prohibited by the site's terms; Wall = technical anti-bot control; Robots = disallowed by robots.txt; Login = gated.

| Source | Cost | Coverage | Depth | Per-round stats | Scorecards | Freshness | Licence / commercial use | Our access | Ingestion effort | Maintenance | Sustainability | Lock-in |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| **fight-canon-db** (GitHub release) | $0 | 12,451 promotion labels; UFC complete | 1963-present | Yes: UFC Stats, PFL, Oktagon, Sofascore | Per-round, from 1997 (MMA Decisions) | Daily; had 9 of 14 bouts of a card still in progress | MIT (code/compilation); upstream ToS not cleared | OK (we download a file from GitHub) | Very low: one SQLite file, documented schema | Low: schema drift checks | Weak: new, single maintainer, depends on bypassing a wall | None once snapshotted |
| **Greco1899/scrape_ufc_stats** | $0 | UFC only | 1994-03-11 to 2026-11-21 (no UFC 1) | Yes | Totals only, as text | Daily job; last refresh 2026-11-22 | GPL-3.0 on repo | OK | Low, but name-keyed (no fighter IDs in stats) | Medium: name joins | Unclear: its scraper has no wall handling | None |
| **Wikipedia** | $0 | UFC complete; major promotions good | 1993-present | No | Totals in method text | Hours; all 14 results of the 2026-12-05 card present by 00:27 UTC | CC BY-SA 4.0; commercial use allowed with attribution and share-alike | OK (API intended for bots) | Medium: wikitext templates | Medium: template and naming drift | Strong | None |
| **Wikidata** | $0 | 4,805 MMA fighters | n/a | No | No | Community-edited | CC0 | OK | Low: SPARQL | Low | Strong | None |
| **ufcstats.com** | $0 | UFC complete; partial PRIDE/WEC/Strikeforce/DWCS | 1993-present | Yes (the origin) | Totals per judge | During the event; corrections for ~3 weeks | UFC ToS: no robots | **Wall + ToS** | Low if allowed | High now: wall changes | Hostile trend | n/a |
| **UFC live-stats JSON** (CloudFront) | $0 | UFC only | Event IDs start at UFC 92 (2008-12-27); older not probed | Yes, richest available | Per-round, official | Live | UFC ToS: no robots | **ToS** (no technical barrier) | Very low: clean JSON | Low | Undocumented; can change | n/a |
| **ufc.com** pages | $0 | UFC only | Current roster, events | Career aggregates only | No | Live | UFC ToS: no robots; `crawl-delay: 15` | **ToS** | Medium | Medium | n/a | n/a |
| **Sherdog** | $0 | Worldwide, most complete records | 1990s-present | No | No | Day of event | ToS: no aggregation for use elsewhere | **ToS** | Medium | Medium | n/a | n/a |
| **Tapology** | $0 | Worldwide incl. regional/amateur | Deep | No | No | Fast | robots.txt disallows AI crawlers; ToS not read | **Robots (AI)** | n/a | n/a | n/a | n/a |
| **MMA Decisions** | $0 | Decisions, many promotions | 1997-present | No | Per-round, per-judge | Days | robots.txt disallows all unlisted bots | **Robots** | n/a | n/a | n/a | n/a |
| **FightMatrix** | $0 web; API via Polydata (price not public) | Worldwide rankings | Historical rankings | No | No | Weekly | Generic terms, no scraping clause; robots allow all | OK technically; licensing channel exists | Medium | Medium | Stable | Low |
| **NSAC result PDFs** | $0 | Nevada events only | 2020+ indexed by year | No | Totals and judge names | Days after event | Public record | OK | Medium: PDF text | Low | Strong | None |
| **ABC registry (mmareg.com)** | Fee schedule | Official records | n/a | No | No | n/a | Members | **Login** | n/a | n/a | n/a | n/a |
| **Kaggle / HF datasets** | $0 | UFC | Varies | Some | Rarely | Mostly stale or vendor samples | CC0 / CC BY / MIT / GPL | OK | Low | Low | Individually weak | None |
| **BALLDONTLIE MMA** | $0 / $9.99 / $39.99 per month | "UFC comprehensively… very limited data for other MMA leagues" | Not stated | **No** (per-fight totals) | No | Live aggregates | Commercial use and permanent retention allowed; no reselling as an API | OK | Very low: REST | Very low | Vendor-dependent | Medium (their IDs, their schema) |
| **Sportradar UFC** (ex-IMG Arena) | Quote; third-party estimate EUR 1,300+/mo | UFC official | n/a | Yes (claimed) | n/a | Live | Licensed | OK if paid | Low | Low | Strong | High |

---

## 3. Per-source notes for the ingestion engineer

### 3.1 ufcstats.com (origin of UFC statistics)

**Status: blocked. Do not build against it.**

- `robots.txt` is `User-agent: * / Allow: /` (sample: `data/samples/ufcstats/robots.txt`), but every content URL returns a 2,978-byte challenge page titled `Loading…` with body `Checking your browser…`. The page embeds a pure-JS SHA-256, a hex `nonce` and a `target` prefix of zeros, finds `n` such that `sha256(nonce + ':' + n)` starts with the target, POSTs `nonce` and `n` to `/__c`, then reloads; a session cookie unlocks browsing. Sample: `data/samples/ufcstats/events_completed_all.html`.
- Redirect chain: `http://ufcstats.com/…` 301 to `https://ufcstats.com:443/…` 301 to `https://www.ufcstats.com:443/…`. Server header `gunicorn` behind `awselb/2.0`. The site was re-platformed; the challenge is custom, not Cloudflare.
- Dating the wall (Wayback CDX, `data/samples/ufcstats/wayback_cdx_events_completed_2026.json`): 10 captures from January to 2026-05-11 are full-size; captures on 06-10, 07-12, 07-16, 08-01, 10-11, 10-14, 11-01 and 11-03 are challenge-sized; 09-22 is a real page. I fetched three of these to confirm (05-11 real, 06-10 wall, 09-22 real). fight-canon-db's first commit (2026-09-27) already contained a solver, and a commit on 2026-11-28 is titled "UFC Stats: read the browser check's new difficulty, and use its new address", so the operator is actively changing it.
- Terms: the footer of the archived real page links `Terms of Use` to `https://ufc.com/terms` and `Privacy Policy` to `https://ufc.com/privacy-policy`. See 3.2 for the clause.
- I made 5 requests to this host in total and stopped.

**Structure, for reference only.** Not verified live. Sources: the Wayback capture of 2026-05-11 (`data/samples/ufcstats/wayback/`), and the parser and HTML fixtures of fight-canon-db, whose release of 2026-12-05 19:31 UTC shows the parser still works.

| Page | URL pattern | Key selectors and fields |
|---|---|---|
| Completed events | `/statistics/events/completed?page=all` (default is 25 per page, `?page=N`) | `table.b-statistics__table-events`; each row has `a[href*="event-details/<16 hex>"]`, `span.b-statistics__date` (`May 09, 2026`), and a location cell. Newest first. The first row (`tr.b-statistics__table-row_type_first`, `next.png` icon) is the next upcoming card, so filter by date |
| Upcoming events | `/statistics/events/upcoming` | Same table |
| Event | `/event-details/<16 hex>` | Title in `span.b-content__title-highlight`; `Date:` and `Location:` list items; fight table columns `W/L, Fighter, Kd, Str, Td, Sub, Weight class, Method, Round, Time`; row links to `fight-details/<id>` and two `fighter-details/<id>`; bonus icons `belt.png`, `fight.png`, `perf.png`, `sub.png`, `ko.png` |
| Fight | `/fight-details/<16 hex>` | Two `b-fight-details__person` blocks with status `W`/`L`/`D`/`NC`, fighter link, nickname; `i.b-fight-details__fight-title` (for example `UFC Women's Flyweight Title Bout`); labels `Method:`, `Round:`, `Time:`, `Time format:` (for example `5 Rnd (5-5-5-5-5)`), `Referee:`, `Details:` (finish detail or `Judge Name 28 - 29.` per judge). Two stat tables, each as fight totals and per round: Totals (`KD, Sig. str., Sig. str. %, Total str., Td, Td %, Sub. att, Rev., Ctrl`) and Significant Strikes (`Sig. str, Sig. str. %, Head, Body, Leg, Distance, Clinch, Ground`). Each cell holds two `<p>`, one per fighter |
| Upcoming fight | same URL pattern | "Tale of the tape" matchup table: record, average fight time, height, weight, reach, stance, DOB, SLpM, accuracy, SApM, defence, takedown and submission averages |
| Fighter | `/fighter-details/<16 hex>` | Name, `Record: 4-6-0`, nickname in `p.b-content__Nickname`; `Height: 5' 11"`, `Weight: 155 lbs.`, `Reach: 66"`, `STANCE:`, `DOB: Jul 03, 1983`; career block `SLpM, Str. Acc., SApM, Str. Def, TD Avg., TD Acc., TD Def., Sub. Avg.`; full fight history table, which includes fights from events absent from the events list (PRIDE, DWCS, and so on) |

Value formats: `13 of 27` for landed of attempted; `m:ss` for control time; `--` or `---` for unknown, which must become NULL and never 0.

Quirks, all observed in the derived datasets:

- Control time is blank for 1994-1999. 21 early fights (1994-1998) have no stats at all.
- Fighter order is red corner then blue corner only from 2010-03-21. Before that the winner is usually listed first, so position leaks the result.
- Events get renamed: 25 fight IDs appear under both "Noche UFC: …" and "UFC Fight Night: …" in Greco's CSV. Key on the 16-hex IDs, never on names.
- One event has the same pairing twice (Sakuraba vs. Silveira, UFC Ultimate Japan, 1997), which breaks any (event, bout) key.
- Stats are revised after posting. Between Greco's single scrape and fight-canon's 21-day re-read I found four control-time changes in October 2026 fights, each of 1 to 7 seconds.
- Nine fighter names are shared by two different people (two Bruno Silvas, two Jean Silvas, two Michael McDonalds, and so on).
- Speed: on 2026-12-05 the fight-canon build at 19:31 UTC already held full per-round stats for 9 preliminary bouts of the Riyadh card while the main card was still to come. Stats post bout by bout during the event.

### 3.2 ufc.com and the UFC live-stats JSON

**Status: off-limits by ToS. Technically the richest source.**

- `robots.txt` (`data/samples/ufc_com/robots.txt`): `crawl-delay: 15`; disallows `/search`, `/athletes/all?*`, `/trending/all?*`, `/watch/library?*`, `/taxonomy/term/`, `/facets-block-ajax`, admin and user paths. Athlete, event and rankings pages are not disallowed. Sitemap at `https://www.ufc.com/sitemap.xml`.
- Terms, `https://www.ufc.com/terms` (`data/samples/ufc_com/terms.html`): "You may not use any 'deep-link', 'page-scrape', 'robot', 'spider' or other automatic device, program, algorithm or methodology, or any similar or equivalent manual process, to access, acquire, copy or monitor any portion of the Site or any Content, or in any way reproduce or circumvent the navigational structure or presentation of the Site or any Content, to obtain or attempt to obtain any materials, documents or information through any means not purposely made available through the Site."
- I fetched four pages at 16-second spacing, plus robots.txt.

Page structure (Drupal):

| Page | URL | Notes |
|---|---|---|
| Athlete | `/athlete/<slug>` (for example `alex-pereira`) | `.c-bio__label` / `.c-bio__text` pairs: Status, Place of Birth, Trains at, Fighting style, Age, Height (`76.00`), Weight, Octagon Debut, Reach, Leg reach. `.c-stat-compare__*`: Sig. Str. Landed per minute, Absorbed, Takedown avg, Submission avg, Sig. Str. Defense, Takedown Defense, Knockdown Avg, Average fight time. `.c-stat-3bar__*`: strikes by position and wins by method. Leg reach and "Trains at" are not on ufcstats |
| Event | `/event/<slug>` (for example `ufc-300`) | `div.c-listing-fight[data-fmid]` per bout (the fight ID for the JSON API); `.c-listing-fight__class-text`, corner names, outcome, odds, awards. `drupalSettings` JSON in `<script data-drupal-selector="drupal-settings-json">` holds `ufcLiveStatsApi.baseUrl` and `eventLiveStats.event_fmid` |
| Rankings | `/rankings` | 24 `div.view-grouping` blocks (divisions plus pound-for-pound lists); champion in `.rankings--athlete--champion h5`; rows `td.views-field-weight-class-rank` and `td.views-field-title`. Ties occur (two fighters at rank 1) |

**Live-stats JSON** (found in `drupalSettings` on every event page):

```
base: https://d29dxerjsp82wz.cloudfront.net/api/v3
GET  /event/live/<event_fmid>.json     e.g. 1192 = UFC 300
GET  /fight/live/<fight_fmid>.json     e.g. 11234 = Pereira vs. Hill
```

No authentication, no robots.txt (404), no challenge. I made 6 requests. Samples in `data/samples/ufc_com/livestats_api/`.

- `LiveEventDetail`: `EventId, Name, StartTime, TimeZone, Status, Organization, Location{City,State,Country,TriCode,VenueId,Venue}, FightCard[]`.
- Each fight: `FightId, FightOrder, Status, CardSegment, CardSegmentStartTime, CardSegmentBroadcaster, Fighters[2], Result, WeightClass{WeightClassId,CatchWeight,Weight,Description,Abbreviation}, Accolades[{Type:'Belt',Name}], Referee{RefereeId,FirstName,LastName}, RuleSet{PossibleRounds,Description}, FightNightTracking[{ActionId,Type,RoundNumber,RoundTime,Timestamp}]`.
- Each fighter: `FighterId, MMAId, Name{FirstName,LastName,NickName}, Born{City,State,Country,TriCode}, FightingOutOf{…}, Record{Wins,Losses,Draws,NoContests}, DOB, Age, Stance, Weight, Height, Reach, UFCLink, WeightClasses[], Corner ('Red'/'Blue'), WeighIn, Outcome{OutcomeId,Outcome}, KOOfTheNight, SubmissionOfTheNight, PerformanceOfTheNight`.
- `Result`: `Method, EndingRound, EndingTime, EndingStrike, EndingTarget, EndingPosition, EndingSubmission, EndingNotes, FightOfTheNight, FightScores[{JudgeId, JudgeFirstName, JudgeLastName, Fighters[{FighterId, Score}]}]`, and on the fight endpoint `RoundScores[{Judge…, Rounds[{RoundNumber, Fighters[{FighterId, Score}]}]}]`.
- Fight endpoint adds `OfficialStats` (bool), `FightStats[2]` and `RoundStats[2].Rounds[]`, each with: `Knockdowns`; `TotalStrikes{Attempted,Landed}`; total strikes by `Head/Body/Leg/Clinch/Ground`; `SigStrikes{Attempted,Landed,Accuracy}`; significant strikes by `Head/Body/Leg`, by `Distance/Clinch/Ground`, and by all nine position-and-target combinations (`SigDistanceHeadStrikesLanded` …); `Takedowns{Attempted,Landed,Accuracy}`; `Reversals`; `SubmissionsAttempted`; and times `NeutralTime, StandingTime, DistanceTime, ClinchTime, GroundTime, ControlTime, ClinchControlTime, GroundControlTime, MiscGroundControlTime, GuardControlTime, HalfGuardControlTime, SideControlTime, MountControlTime, BackControlTime`.

Quirks:

- `Record`, `Age`, `Weight` and `WeightClasses` on a fighter are **current values, not as of the fight**. The UFC 300 payload (April 2024) shows Pereira as 13-4, age 39, Heavyweight. `WeighIn` (205.0) is as of the fight. Using `Record` as a feature leaks the future.
- Event IDs are not chronological from 1993: `EventId 1` is UFC 92 (2008-12-27), `600` is UFC 154 (2012-11-17), `1192` is UFC 300. Judges' totals were present for the 2012 fight; per-round scores were present for the 2024 fight. I did not probe how far back per-round stats or scores go.
- There is no listing endpoint that I found; event IDs come from ufc.com event pages.

### 3.3 fight-canon-db (recommended primary)

- Repo `https://github.com/Jadevit/fight-canon-db`, MIT, created 2026-09-27, last push 2026-12-05. Site `https://fightcanon.com`. Static JSON per fighter and event at `https://db.fightcanon.com/v1/` (not sampled).
- Download: `https://github.com/jadevit/fight-canon-db/releases/latest/download/canon.db`. Tags are `db-YYYY-MM-DD-HHMM`. **Releases are pruned to the newest 30 plus the first of each month**, so archive what we ingest.
- On disk: `data/external/fight_canon_db/canon.db`, 185,298,944 bytes, sha256 `8171d99c074e91cef6f3fd292766dbd5e203273eff6f89c3fbd6a24b984697fa`, `PRAGMA quick_check` ok.
- Upstream sources per its README: UFC Stats (fights and round stats), Sherdog (cards worldwide, pro records), PFL and Oktagon (own stats), Sofascore (third-party stats for ONE, RIZIN, KSW, ACA and others), MMA Decisions (scorecards, media scores), BestFightOdds (odds). Daily GitHub Action at 10:17 UTC re-reads the last 21 days of UFC Stats.

Row counts (my profile, matches its `summary.json`):

| Table | Rows | Notes |
|---|---|---|
| `events` | 61,860 | 1963-12-02 to 2026-12-05; UFC 800 events from 1993-11-12; no future events |
| `fights` | 374,492 | UFC 9,031 |
| `fight_participants` | 748,984 | two per fight; `result` W/L/D/NC; `corner` 0/1 |
| `fighters` | 181,010 | |
| `round_stats` | 77,034 | by `source`: ufcstats 51,428 rows / 11,371 fights; sofascore 19,728 / 4,471; oktagon 4,738 / 1,080; pfl 1,140 / 249 |
| `judge_scores` | 111,858 | per judge, per round, per fighter; mmadecisions 6,096 fights 1997-2026; ufc.com 565 fights 2020-08 to 2024-11 |
| `media_scores` | 116,254 | journalists' totals |
| `odds` | 52,226 | 26,113 fights (sibling scope) |
| `fighter_aliases` / `event_aliases` / `fight_aliases` | 213,349 / 65,645 / 386,090 | `(source, source_id)` crosswalk: ufcstats 16-hex IDs, Sherdog numeric IDs, mmadecisions, bestfightodds, pfl, oktagon, sofascore |

Schema essentials (`canon_db/schema.sql` in the repo has a comment on every table):

- `fighters(fighter_id, name, nickname, dob, height_in, reach_in, weight_lbs, stance, wins, losses, draws, no_contests, nationality, sex)`
- `events(event_id, name, date, location, promotion)`
- `fights(fight_id, event_id, weight_class, title_fight, scheduled_rounds, method, end_round, end_time, time_format, referee, details, overturned, no_contest, bout_type)`
- `round_stats(fight_id, fighter_id, round, knockdowns, sig_str_land, sig_str_att, total_str_land, total_str_att, td_land, td_att, sub_att, reversals, ctrl_sec, head_*, body_*, leg_*, dist_*, clinch_*, ground_*, source)`; always filter on `source`.
- `judge_scores(fight_id, fighter_id, round, judge, score, deduction, source)`

UFC coverage and quality, measured:

- 9,009 of 9,031 UFC fights have ufcstats round stats; the 22 without are all 1994-1998.
- No UFC fight is missing method, round, time or referee. 40 lack `scheduled_rounds`, 1 lacks `weight_class`.
- `weight_class` is the raw bout title with 132 distinct values for UFC (`Lightweight Bout`, `UFC Welterweight Title Bout`, `Road To UFC 1 Bantamweight Tournament Title Bout`). We must normalise it into division, title flag and tournament flag.
- Per-round scorecards cover 3,634 of 4,182 UFC decisions overall and essentially all since 2021 (256/256, 239/239, 248/248, 281/281, 255/256, 229/230 for 2021-2026).
- Bios for the 2,790 fighters with a UFC fight: DOB 96%, height 99%, stance 97%, reach 76%, nickname 66%, **nationality 1.5% (43 fighters)**. For the 1,318 who fought in the UFC since 2020, DOB, height, reach and stance are each missing for at most 3. Nationality has to come from Wikidata.
- Those UFC fighters have 62,720 fight participations in total, so pre-UFC careers are present.
- 5,684 names are shared by more than one fighter row across the whole database (three different "Alex Pereira"). Never join on name.
- `fighters.wins/losses` are current totals from UFC Stats. Derive as-of-fight records from `fights`.
- No fight-order column, no venue (city only), no performance bonuses, no weigh-in weights, no attendance.
- Upstream identity policy is sound: a fighter is linked to a source ID only through a shared fight within a day, never by name alone; merges are recorded in `merged_ids`.

### 3.4 Greco1899/scrape_ufc_stats (verification)

- `https://github.com/Greco1899/scrape_ufc_stats`, GPL-3.0, 179 stars, 53 forks. Daily Cloud Run job; commits only when data changes. Last five: 11-01, 11-08, 11-15, 11-18, 11-22 (2026). Its library is plain `requests` with no wall handling, so whether it survives is unknown; the next refresh after the 2026-12-05 card is the test.
- Files and shapes:

| File | Rows | Columns |
|---|---|---|
| `ufc_event_details.csv` | 798 | `EVENT, URL, DATE, LOCATION` |
| `ufc_fight_details.csv` | 9,040 | `EVENT, BOUT, URL` |
| `ufc_fight_results.csv` | 9,040 | `EVENT, BOUT, OUTCOME, WEIGHTCLASS, METHOD, ROUND, TIME, TIME FORMAT, REFEREE, DETAILS, URL` |
| `ufc_fight_stats.csv` | 42,492 | `EVENT, BOUT, ROUND, FIGHTER, KD, SIG.STR., SIG.STR. %, TOTAL STR., TD, TD %, SUB.ATT, REV., CTRL, HEAD, BODY, LEG, DISTANCE, CLINCH, GROUND` |
| `ufc_fighter_details.csv` | 4,629 | `FIRST, LAST, NICKNAME, URL` |
| `ufc_fighter_tott.csv` | 4,630 | `FIGHTER, HEIGHT, WEIGHT, REACH, STANCE, DOB, URL` |

- Date range 1994-03-11 (UFC 2) to 2026-11-21. **UFC 1 is missing** (8 fights).
- Problems: the stats and results files carry no fighter IDs, only names; `EVENT` and `METHOD` have trailing spaces in every row; 25 fight URLs are duplicated under renamed events, leaving 9,015 unique fights; one duplicate `(EVENT, BOUT)`; 42 all-null stat rows (21 fights); 3 event names in results that are absent from the events file; per-round rows only (no totals rows, which is fine); reach missing for 2,140 of 4,630 fighters, DOB for 779, stance for 1,023, height for 518.

### 3.5 Wikipedia (recommended secondary)

- API: `https://en.wikipedia.org/w/api.php`. Licence CC BY-SA 4.0. Wikimedia's User-Agent policy asks for a descriptive UA with contact details; production must set one (project URL or a role mailbox). Send requests serially and honour `maxlag`.
- Fetch wikitext: `action=query&prop=revisions&rvprop=content|timestamp|ids&rvslots=main&titles=A|B|…&format=json&formatversion=2` (up to 50 titles per request), or `action=parse&page=<title>&prop=wikitext`. Use `redirects=1`. Rendered HTML is at `/api/rest_v1/page/html/<title>` if preferred.
- Enumerate events from `List of UFC events` (sections: 3 "Scheduled events", 4 "Past events").
- Event page templates:

```
{{Infobox MMA event |name= |promotion= |date={{start date|2024|04|13}} |venue= |city= |attendance= |gate= |buyrate= …}}
{{MMAevent}}
{{MMAevent card|Main card}}
{{MMAevent bout
|Light Heavyweight
|[[Alex Pereira]] (c)
|def.
|[[Jamahal Hill]]
|KO (punches)
|1
|3:14
|For the [[UFC Light Heavyweight Championship]].
}}
{{MMAevent card|Preliminary card (ESPN / ESPN+)|header=no}}
…
{{MMAevent end|notes=yes}}
```

  Positional parameters of `MMAevent bout`: weight class, fighter A (winner when the relation is `def.`; `(c)` marks a champion), relation, fighter B, method with detail and scores (`Decision (split) (28–29, 29–28, 29–28)`), round, time, notes. A "Bonus awards" section lists Fight and Performance of the Night.
- Fighter page: `{{Infobox martial artist}}` (`birth_date={{Birth date and age|1987|07|07}}`, `birth_place`, `height`, `weight`, `reach`, `weight_class`, `style`, `team`, …) and a "Mixed martial arts record" section: `{{MMArecordbox|ko-wins=…}}`, `{{MMA record start}}`, then one table row per fight: result (`{{yes2}}Win` / `{{no2}}Loss`), running record, opponent, method, event, `{{dts|2025|October|4}}`, round, time, location, notes. Upcoming bouts sit in HTML comments.
- Proof of concept: `data/scratch/datasrc/wiki_parse.py` parses the bout templates with `mwparserfromhell`. On Python 3.14 that package has no wheel and the C build fails for lack of `Python.h`; set `WITH_EXTENSION=0` to use the pure-Python tokenizer.
- Caveats: names carry diacritics and differ from other sources (`Mateusz Rębecki` / `Mateusz Rebecki`, `Park Jun-yong` / `JunYong Park`, `Mehemmedeli Osmanli` / `Mahammadali Osmanli`, `Bruno Gustavo da Silva` / `Bruno Silva`, `Bobby Green` / `King Green`). Resolve through wikilink target to Wikidata QID to source IDs, not by string. No referee and no stats. Anyone can edit, so treat a fresh revision as provisional and re-read after a few days.

### 3.6 Wikidata (recommended identity crosswalk)

- Endpoint `https://query.wikidata.org/sparql?format=json&query=…`, licence CC0.
- Occupation mixed martial artist is `wd:Q11607585` (`wdt:P106`). Measured property coverage across its 4,805 fighters:

| Property | ID | Fighters |
|---|---|---|
| sex | P21 | 4,764 |
| date of birth | P569 | 4,510 |
| citizenship | P27 | 4,422 |
| Sherdog fighter ID | P2818 | 4,302 |
| place of birth | P19 | 3,873 |
| Tapology fighter ID | P9728 | 2,177 |
| UFC athlete ID (the ufc.com slug) | P9722 | 1,865 |
| height | P2048 | 1,312 |
| Bellator fighter ID | P9726 | 678 |
| mass | P2067 | 647 |
| ESPN.com MMA fighter ID | P10073 | 438 |
| Fight Matrix fighter ID | P9724 | 181 |

- 3,042 of the fighters with a Sherdog ID have an English Wikipedia article.
- Joined to canon.db on Sherdog ID: 4,221 matched, covering 2,048 of the 2,790 UFC fighters (73%).
- There is no stance or reach property in use. Heights are sparse and noisy.
- Working queries are in the request log; result samples in `data/samples/wikidata/`.

### 3.7 Sherdog

**Status: off-limits by ToS.**

- `robots.txt` allows everything. Terms, `https://www.sherdog.com/terms-of-use`: "You agree not to use or launch any automated system, including without limitation, 'robots,' 'spiders,' 'offline readers,' etc., that accesses the Service in a manner that sends more request messages to the Company servers than a human can reasonably produce in the same period of time by using a conventional on-line web browser, and you agree not to aggregate or collate any of the content available through the Service for use elsewhere."
- The first half permits human-rate automation; the second half prohibits exactly what a database build does.
- Structure, from two sample pages (7 requests in total including robots, home, terms and two wrong-ID probes): fighter `/fighter/<Slug>-<id>` and event `/events/<Slug>-<id>`. The numeric ID is the key; a wrong slug redirects to the right one. Fighter pages carry schema.org microdata (`itemprop="birthDate"`, `height`, `weight`, `nationality`, `addressLocality`, `memberOf` for the gym) and `div.module.fight_history` tables (`Result, Fighter, Event, Method/Referee, R, Time`). Event pages use `itemprop="subEvent"` blocks with fighter, record, result, method, referee, round and time.
- Its data reaches us already through fight-canon-db (180,602 fighter aliases, 61,868 event aliases).

### 3.8 Tapology, MMA Decisions, ESPN, ABC registry

- **Tapology** `robots.txt` names and disallows `GPTBot, Google-Extended, anthropic-ai, Claude-Web, Claudebot, CCBot, FacebookBot, Meta-ExternalAgent, Meta-ExternalFetcher, PerplexityBot, Omgili`, with no general rule. An AI-agent-driven pipeline is what that list targets, so I fetched nothing beyond robots.txt and did not read its ToS. Two searches failed to surface the ToS text. Treat as off-limits. Wikidata holds 2,177 Tapology IDs if we ever license access.
- **MMA Decisions** `robots.txt` allows a long list of named search engines and ends with `User-agent: * / Disallow: /`. Off-limits. Its scorecards reach us through fight-canon-db (107,028 rows).
- **ESPN** `robots.txt` disallows `anthropic-ai`, `GPTBot`, `CCBot` and others site-wide. Its undocumented JSON hosts were not probed. Off-limits.
- **ABC**: `abcboxing.com` links its "MMA Record Keeper" to `https://www.mmareg.com`, which is a login page ("Combat Registry"). The ABC's criteria require the registry to hold name, aliases, DOB, birthplace, national ID, bout results and suspensions, backed only by commission-issued official results, and to publish a fee schedule. Not public. The ABC also publishes yearly event and bout counts (2025: 581 events, 3,982 bouts) but no bout-level data.

### 3.9 FightMatrix

- `robots.txt`: `User-agent: * / Disallow:` (allow all). Terms at `/terms-conditions/` are generic boilerplate dated 2018-08-16 with no clause on automated access or reuse.
- The site links "PolyData" (`https://www.polydata.co/fight-matrix`), which presents Fight Matrix rankings with an API product; pricing is not public. That is the proper licensing channel.
- Value to us is limited: its rankings are its own computed product. We intend to compute our own ratings, and copying theirs wholesale would be free-riding even where terms are silent. Not sampled beyond home and terms.

### 3.10 Athletic commission records

- **Nevada (NSAC)**: `https://www.boxing.nv.gov/results/2026-results/` lists 61 PDFs for 2026 (MMA, boxing, slap), named `/siteassets/results2/2026-results/MM-DD-YY_MMA_REDACTED.pdf`. Older URLs under `/uploadedFiles/boxingnvgov/content/results/` redirect. `robots.txt` only disallows CMS paths.
- The PDFs are Word exports with a real text layer; `pypdf` extracts them cleanly. Sample `data/samples/commissions/nsac_01-24-26_MMA_REDACTED.pdf` (2 pages) gives: date, venue, officials (referees, judges, timekeepers, doctors), promoter, and per bout the fighters' legal names and home towns, result sentence, scores with judge surnames (`48-47; 49-46; 49-46 / Bell, Cleary, D'Amato`), referee, scheduled rounds, official weights (`155.0 / 154.0`), federal ID numbers (`109-375`), and remarks such as titles.
- This is the legal record for Nevada cards and a good verifier for scores, referees and weights. It has no per-round scores and no stats.
- **California (CSAC)** posts per-event result PDFs under `https://www.dca.ca.gov/csac/events/results/<year>/`. **Pennsylvania** lists results by year on `pa.gov`. **Georgia** posts PDF forms. None publishes CSV or an API (search results only; not sampled). Coverage is per jurisdiction, so commissions can verify but cannot be a primary source.

### 3.11 Kaggle and Hugging Face

Unauthenticated listing and download both work: `https://www.kaggle.com/api/v1/datasets/list?search=ufc&sortBy=votes|updated` and `https://www.kaggle.com/api/v1/datasets/download/<owner>/<slug>`.

| Dataset | Updated | Licence | Assessment |
|---|---|---|---|
| `jerzyszocik/ufc-rankings-history` | 2026-12-03 | CC0 | **Downloaded.** 106,190 rows, columns `date, weightclass, fighter, rank`; 546 snapshots from 2013-02-04 to 2026-12-03 (27 to 49 per year); rank 0 is champion. Problems: names only, 119 null fighters, five spellings of the pound-for-pound lists, ties and a stray rank 16 |
| `martj42/ufc-rankings` | 2026-06-06 | CC0 | Predecessor of the above |
| `rajeevw/ufcdata` | 2021-03-21 | CC0 | Most popular (34,569 downloads); stale |
| `mdabbert/ultimate-ufc-dataset` | 2026-04-01 | CC BY 4.0 | Per-fight with odds; already on disk via the sibling research |
| `neelagiriaditya/ufc-datasets-1994-2025` | 2026-08-11 | CC0 | ufcstats-derived; behind |
| `aminealibi/ufc-fights-fighters-and-events-dataset` | 2026-04-01 | CC0 | ufcstats-derived; behind |
| `jossilva3110/ufc-dataset-1994-2026` | 2026-03-13 | MIT | ufcstats-derived; behind |
| `citoapi/*`, HF `aidancoit9203/*`, `sportsdatahq/*`, `noahowsh/fighterapi-season-pack` | Dec 2026 | CC BY / CC0 / other | Small samples (6 KB to 2 MB) published to market paid APIs |
| HF `JesterLabs/UFC_FIGHT_ROUNDS_DATA` | 2024-12-09 | none stated | Stale |

No dataset here beats fight-canon-db or Greco on completeness or freshness. Only the rankings history adds something new. I found no peer-reviewed or DOI-registered MMA dataset; the R package `mtoto/ufc.stats` is another ufcstats mirror (not examined).

### 3.12 BALLDONTLIE MMA API

Verified from `https://mma.balldontlie.io/` and `https://www.balldontlie.io/openapi/mma.yml` (samples in `data/samples/balldontlie/`).

| Tier | Monthly | Annual | Rate limit | Endpoints |
|---|---|---|---|---|
| Free | $0 | | 5 req/min | Leagues, Events, Fighters |
| ALL-STAR | $9.99 | $95.90 | 60 req/min | plus Fights, Rankings |
| GOAT | $39.99 | $383.90 | 600 req/min | plus Fight Statistics, Betting Odds, Expanded Betting Markets |
| ALL-ACCESS | $299.99 | $2,879.90 | | every league |

- Pricing is per league. A 7-day GOAT trial exists (payment method required, 5 req/min during trial, one per league per account).
- **`agentdocs/BalldontlieMMAAPI.md` is out of date**: it lists `/fights` as GOAT. Current docs put Fights and Rankings in ALL-STAR and Fighters in the free tier.
- Endpoints under `https://api.balldontlie.io/mma/v1`: `/leagues`, `/events` (`date`, `year`), `/fighters` (`search`, `fighter_ids[]`), `/fights` (`fight_ids[]`, `fighter_ids[]`, `event_ids[]`), `/rankings` (no filters), `/fight_stats` (`fight_ids[]`, `fighter_ids[]`, `event_ids[]`), `/odds`, `/odds/markets`, `/odds/opening`. Cursor pagination, `per_page` up to 100. Tier gating returns 401.
- Fighter fields: `id, name, first_name, last_name, nickname, date_of_birth, birth_place, nationality, height_inches, reach_inches, weight_lbs, stance, record_wins, record_losses, record_draws, record_no_contests, active, weight_class{…}`. The documentation's own McGregor example has null DOB, height and weight.
- Fight fields: `event{…venue_name, venue_city…}, fighter1, fighter2, winner, weight_class, is_main_event, is_title_fight, card_segment, fight_order, scheduled_rounds, result_method, result_method_detail, result_round, result_time, status, status_state`.
- Fight stats are **one row per fighter per fight; the OpenAPI spec has no round field**: `knockdowns`, significant and total strikes landed/attempted, head/body/leg, the nine `sig_<distance|clinch|ground>_<head|body|leg>` pairs, `takedowns_*`, `takedown_slams`, `slam_rate`, `reversals`, `submissions_attempted`, `control_time_seconds`, `advances`, `advance_to_back`, `advance_to_half_guard`, `advance_to_mount`, `advance_to_side`.
- Origin: their terms say data "may be compiled and aggregated from a variety of third-party sources. We are not the original producer of underlying sports facts". The slam and advance fields do not exist on ufcstats or in the UFC JSON. They resemble ESPN's MMA stat vocabulary as I remember it; I did not verify that.
- Terms (`https://www.balldontlie.io/terms`, last updated 2026-10-20) are unusually permissive: "You may use Data for any lawful personal or commercial purpose, including paid apps, media, analytics, AI, competing products, and resale of original or modified Data… You may not use our Data to offer a sports-data API or equivalent data feed that substitutes for the BALLDONTLIE API." And: "These Terms impose no fixed retention or deletion deadline for lawfully obtained Data. You may retain and continue using that Data and your derived works and models after your subscription or access ends." They add that this "does not provide clearance of third-party rights".
- Historical depth and non-UFC coverage are not stated and I could not test them without a paid key.

### 3.13 Other commercial providers (price points only; none verified first-hand)

| Provider | Price | Source of the figure |
|---|---|---|
| Sportradar UFC API (formerly IMG Arena; legacy hosts reported retired 2026-09-30) | Quote-based annual contracts; EUR 1,300 to 4,990+ per month per a competitor's comparison; 30-day trial with 1,000 requests | Search snippets; the docs page returned 404 / sign-in |
| SportsDataIO MMA | Quote-based | Search snippets |
| API-Sports MMA | Not obtained; its docs returned HTTP 403 to our client | Direct attempt |
| FighterAPI | $19 / $49 / $149 per month | Third-party listing |
| UFCalendar API | From $19 per month | Vendor page via search |
| Oanor MMA API | Free tier; from EUR 7.50 per month | Vendor page via search |
| Polydata (Fight Matrix) | Not public | Vendor page |
| Apify "UFC Stats" / "Sherdog" actors | Pay per result | These are outsourced scrapers of the same restricted sites and inherit the same ToS problem |

---

## 4. Where the data originates, what is permanent, what we can derive

### Origin

- **UFC statistics** are produced by UFC's own scoring operation (historically FightMetric, which became the UFC's official statistician; ufcstats.com is the rebranded FightMetric site, and its archived page still contains a `hosteddb.fightmetric.com` reference). Scorers code each bout live. That one operation feeds ufcstats.com, the ufc.com live-stats JSON and, commercially, the Sportradar/IMG Arena feed. I confirmed the first two agree exactly on two fights. Every "UFC stats" dataset on GitHub, Kaggle and Hugging Face is a copy of ufcstats.com.
- **Results, records and bios** originate with the athletic commissions (official results, weights, scorecards, suspensions), flow to the ABC registry, and are transcribed by Sherdog, Tapology and Wikipedia editors. For events outside commission jurisdictions the promotion is the origin.
- **Scorecards** originate with the commission; UFC publishes them (JSON `RoundScores`, card images), and MMA Decisions transcribes them.
- **Rankings** originate with the UFC's media voting panel and are published only as a current snapshot on ufc.com. History exists only where someone saved snapshots.
- **Non-UFC statistics** come from each promotion (PFL, Oktagon) or from third-party counters (Sofascore) and are not comparable across counting crews.

### Collect once versus refresh

| Data | Volatility | Policy |
|---|---|---|
| Completed bout result, method, round, time | Fixed, except overturns (59 UFC bouts are marked "Overturned") | Ingest once; re-sync monthly for status changes |
| Per-round stats | Revised for up to ~3 weeks | Re-read for 21 days after the event, then freeze |
| Judges' scorecards, referee, event date and venue | Fixed | Once |
| Fighter DOB, height, reach, stance, nationality | Rarely change, but sources disagree | Store every source's value with provenance; choose by rule |
| Nickname, team, weight class, name spelling | Slow | Weekly |
| Win-loss record, streaks, career rates | Change every fight | Never store from a source; derive |
| Rankings | Weekly, and not recoverable later | Snapshot weekly; backfill from the CC0 history |
| Upcoming bouts | Volatile | Sibling scope |

### Derivable from raw fight records

Record and streaks as of any date; age, layoff and experience at fight time; fight totals from rounds; fight duration from `end_round`, `end_time` and `time_format`; the ufcstats career rates (SLpM and SApM as significant strikes per minute, striking accuracy and defence, takedowns and submission attempts per 15 minutes, takedown accuracy and defence); per-position and per-target shares; finish and decision rates; opponent-adjusted metrics; Elo/Glicko ratings and our own rankings; title lineage; judge tendencies and scorecard agreement; debut dates; weight-class history.

---

## 5. Verified empirically versus only claimed

### Verified by direct observation (requests per host, all under the 30 cap; largest was 9)

- ufcstats.com wall, redirect chain, server headers, robots.txt (5 requests). Wall timeline and footer terms link via Wayback (4 requests).
- robots.txt for ufc.com, sherdog.com, tapology.com, fightmatrix.com, mmadecisions.com, espn.com, wikipedia.org, balldontlie.io, boxing.nv.gov.
- Terms text for ufc.com, sherdog.com, balldontlie.io, fightmatrix.com (quoted above from saved copies).
- ufc.com athlete, event and rankings page structure; the live-stats JSON schema on 6 payloads.
- BALLDONTLIE tiers, endpoints and field lists from its docs page and OpenAPI spec.
- Wikipedia event, fighter-infobox and record-table wikitext; Wikidata counts and crosswalk.
- NSAC PDF text extraction.
- Full profiles of canon.db, the Greco CSVs and the rankings CSV.

### Cross-checks

| Comparison | Result |
|---|---|
| UFC JSON vs. ufcstats (via canon.db), UFC 300 Pereira-Hill and Zhang-Yan, all rounds, 22 stat fields | 264 values, 0 mismatches |
| UFC JSON per-round scorecard vs. MMA Decisions (via canon.db), Zhang-Yan, judge Bell | Identical |
| Greco CSV vs. canon.db, every shared UFC fight, per round | 9,014 fights, 42,420 rows, 933,240 values, 22 mismatches (0.002%): post-event corrections in October 2026 fights, and the duplicated Sakuraba-Silveira pairing |
| Wikipedia vs. canon.db, UFC 300 | 13 of 13 agree on winner, round, time |
| Wikipedia vs. canon.db, UFC Fight Night 2026-12-05 | 9 of 9 agree; Wikipedia had all 14 results, canon.db had 9 at its 19:31 UTC build |
| Wikidata DOB vs. canon.db, joined on Sherdog ID | 3,754 compared, 3,406 identical (90.7%); among UFC fighters 1,825 of 2,010 |
| Wikidata height vs. canon.db | 1,140 compared, 886 within one inch (77.7%) |
| Sherdog vs. ufcstats and UFC JSON, referee of Pereira-Hill | **Disagree**: Sherdog says Herb Dean; ufcstats and the UFC JSON say Jason Herzog. I did not resolve which is right |

Takeaways: stat counts are consistent across every copy of the UFC feed; results agree across independent sources; bios and officials are where sources genuinely disagree, so those fields need multi-source provenance and a review queue.

### Claimed, not verified

- ufcstats page structure as of today (from a May 2026 archive and a third-party parser that still works).
- That fight-canon-db's daily pipeline will keep running; that Greco's scraper survives the wall.
- BALLDONTLIE's historical depth, accuracy and the provenance of its stats.
- Sportradar, SportsDataIO, API-Sports and the other vendors' pricing and content.
- Tapology's terms; CSAC, Pennsylvania and Georgia result formats.
- How far back the UFC JSON has per-round stats and scores.
- The general legal points in section 6.

---

## 6. Risks and fallbacks

| Risk | Likelihood | Impact | Mitigation / fallback |
|---|---|---|---|
| fight-canon-db stops updating (wall hardens, takedown, maintainer leaves) | Medium to high within a year | Lose the only policy-compliant feed of new per-round stats | History is already ours. For new events: results from Wikipedia; stat totals from BALLDONTLIE GOAT; or the owner approves the UFC JSON. Monitor `data/summary.json` `coverage.last_event_date` and alert if it lags an event by 48 hours |
| fight-canon-db ships a bad build | Low to medium | Corrupt rows | Its pipeline already refuses to publish when a table shrinks. We add: row-count deltas, diff against the previous snapshot, Greco and Wikipedia agreement checks before promoting a snapshot |
| Provenance challenge to third-party scraped data | Low | Reputational; request to remove | We store facts, not expressive content; keep provenance so any source can be purged; do not republish the raw database or offer it as an API |
| Wikipedia template or page-naming changes; vandalism | Medium | Parser breaks; wrong result briefly | Parse with a wikitext library; require agreement with the primary before publishing; re-read after 72 hours; keep revision IDs |
| CC BY-SA obligations | Certain | Attribution and share-alike apply to content taken from Wikipedia | Attribute Wikipedia on pages that use its content; keep Wikipedia-derived text fields (notes, method detail) separable. Bare facts are not copyrightable, but attribute anyway |
| GPL-3.0 on Greco's repository | Low | Share-alike if we distribute a derivative | Use it for verification only; do not redistribute |
| Identity errors (name collisions, transliteration) | High if careless | Wrong fighter history, corrupt features | Join only on source IDs and shared fights; never on names; manual review queue for new fighters |
| Bio disagreements (about 9% of DOBs differ between sources) | Certain | Age features wrong | Per-field provenance, precedence rules, review queue for conflicts |
| Label leakage (pre-2010 fighter order; current-state records in snapshots) | Certain if ignored | Inflated backtests | Randomise corner for pre-2010-03-21 fights; compute all as-of features from the fight table |
| EU database right, if we serve EU users or use EU-made databases | Unclear | Legal | Get advice before any bulk reuse of an EU-based compiler's database |

Legal background, stated from general knowledge and not checked for this report: US copyright does not protect facts (*Feist v. Rural*) and courts have treated sports scores and statistics as facts (*NBA v. Motorola*); terms of use bind as contract only where there is assent, and courts have been reluctant to treat logged-out collection of public pages as breach or as unauthorised access (*hiQ v. LinkedIn*, *Meta v. Bright Data*); circumventing a technical barrier is where exposure rises. A May 2026 Ropes & Gray alert that surfaced in my searches makes the same last point: bypassing access controls or anti-bot measures "could trigger liability" (https://www.ropesgray.com/en/insights/alerts/2026/05/web-scraping-in-the-age-of-ai-guidance-for-data-owners-and-scrapers). This supports the owner's policy line: the ufcstats wall moved that site from "tolerated" to "do not touch".

---

## 7. Honest comparison against paying for BALLDONTLIE

| | Own canonical DB (recommended) | BALLDONTLIE GOAT |
|---|---|---|
| Cash cost | $0 | $39.99/month, or $383.90/year |
| Per-round stats | Yes, UFC 1994 onward | No |
| Stat fields | ufcstats set: strikes by target and position, takedowns, submissions, reversals, control | Per-fight totals plus position-by-target strikes, slams and position advances |
| Judges' scorecards | Per round, per judge | No |
| Promotions | 374,492 fights worldwide; stats for UFC, PFL, Oktagon and some others | UFC; "very limited" elsewhere |
| Fighter pre-UFC records | Yes | Not stated |
| Rankings | History from 2013 (CC0) | Current snapshot (ALL-STAR and up) |
| Live in-fight updates | No (daily, or bout by bout if we poll releases; not guaranteed) | Yes |
| Legal clarity | Mixed: clean for Wikipedia, Wikidata, NSAC; third-party provenance for the primary | Clear licence from the vendor, with retention and commercial rights; no third-party clearance |
| Engineering effort | Real: ingestion, identity resolution, validation, monitoring | Minimal |
| Reliability | We own the history; new-data supply is fragile | Depends on one small vendor and its own upstream |
| Lock-in | None | Their IDs and schema; mitigated by the retention right |

Conclusions:

1. **Do not pay $39.99 a month as the foundation.** GOAT has no per-round data and no scorecards, which are the two things an analytics product most needs, and it is narrower than what is already on disk for free.
2. **BALLDONTLIE is a good insurance policy, used surgically.** Because its terms let us keep data after cancelling, a single month of GOAT buys a complete pull of UFC per-fight stats with an explicit commercial licence. Hold that in reserve for the day the open upstream fails, or buy it once to benchmark its numbers against ufcstats. Either is an owner spending decision; I did not sign up or start a trial.
3. **The one thing it does that we cannot replicate within policy is live stats during a card.** If live fight-night features matter to the product, GOAT for event months is the compliant way to get them; the alternative is the UFC JSON, which needs the owner's explicit acceptance of the ToS issue.
4. **Keep the free tier** for `/events` and `/fighters`, which cost nothing and give a third opinion on schedules and bios.

---

## 8. Open questions for the owner

1. Is consuming a third party's published scrape (fight-canon-db, Greco) inside the "no ToS violation" line? This report assumes yes, because we never access the restricted sites. If no, the plan loses per-round stats unless question 2 is answered yes or money is spent on a licensed feed.
2. Should we ask UFC for permission to use the live-stats JSON, or accept the ToS risk of using it? It would make us independent of every scraper.
3. Do live in-fight stats matter enough to pay for GOAT during event weeks?
