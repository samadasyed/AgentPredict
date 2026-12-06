# Costs and funding requests

Distilled from the cost audit in `docs/research/system-audit.md` (section 4,
audited 2026-12-05) and the pricing facts in the two data-source reports in
`docs/research/`. Every figure below comes from those reports. List prices are
as published on 2026-12-05. Where a report estimated rather than measured, this
page says so.

**Position in one line:** the site costs about $0.90 a month in cash today, v2
is designed to cost the same, and nothing needs funding right now.

## What the legacy system (v1) costs

"v1" is the live site today: seven containers that relay Polymarket prices and
used to add AI-written explanations of price moves.

| Scenario | Monthly cash cost | Basis |
|---|---:|---|
| **Today, as running** | **about $0.90**, plus a share of the server's electricity | Domain only. Every paid feature has lapsed. |
| As designed, fully working | about $45 to $62 | BallDontLie "GOAT" tier $39.99 + Gemini about $3 to $21 + domain. (The components add up to $43.89 to $61.89; $45 to $62 is the audit's rounding.) |
| Same, if Pinecone is on its Standard plan | add $50 | Pinecone's Standard plan has a $50 monthly minimum. Which plan the account is on could not be determined. |

At the roughly 46 real visitor sessions a month seen in the logs, the
as-designed system cost about $1.00 to $1.35 per session.

Line by line:

| Item | What it was for | Cost now | Cost when working |
|---|---|---|---|
| Google Gemini API | Writing the "why the odds moved" explanations, and embeddings (turning text into numbers for search) | $0: prepaid credits ran out on 2026-10-04 and every call is rejected | About $0.003 per explanation (range $0.0008 to $0.006). At the observed 115 a day: about $3 (floor), $10 (central), $21 (ceiling) a month. An estimate; see caveats. |
| Pinecone | Vector database holding the system's own past messages (7,210 entries, about 25 MB) | $0 if on the free Starter plan, which the usage is consistent with; $50 if on Standard | Same |
| BallDontLie MMA API | Schedule and live fight statistics | $0: the key is on the Free tier today; paid data stopped flowing 2026-10-06 | $39.99 a month (or $383.90 a year) |
| Polymarket API | Market prices | $0 | $0 |
| Cloudflare (DNS, CDN, tunnel, analytics) | Serving the site | $0; only free-plan features are in evidence | Same; plan not confirmable |
| Domain `agentpredictmma.com` | — | About $0.90 a month: a .com at cost is $10.44 to $11.17 a year depending on the source, before a registry increase of about $0.71 on 2026-11-01. Expires 2027-07-09. | Same |
| Hosting | Owner's home server, shared with other projects | Electricity only, already being paid | Same |
| Tailscale, GitHub, Docker Hub, TLS certificate | Admin access, source code, base images | $0 (free tiers) | $0 |

Two costs that are not cash:

- **Electricity.** The audit *estimates* $9 to $13 a month for the whole
  machine, assuming it idles at 80 to 120 W and power costs $0.15 per kWh.
  Neither assumption was measured. v1 uses under 0.2% of the machine's CPU, so
  its share is small and the machine runs regardless.
- **Home bandwidth.** v1 downloads about 5.8 GB a day (about 175 GB a month)
  from Polymarket on the residential line, at least 98% of it identical
  repeats, because it polls every 5 seconds a list that changes every 5
  minutes.

### What could not be verified without the owner's dashboards

- **Gemini:** how much credit was prepaid, when, and what used it up. The
  balance hit zero 3 hours 47 minutes after a 12-day outage, having paid for
  only 8 explanations that night, which suggests it was already nearly empty or
  that another project shares the billing account. Whether automatic top-up is
  off is unknown. The real cost per explanation cannot be measured while calls
  are rejected, and no usage data was ever logged.
- **BallDontLie:** whether GOAT was a paid subscription that failed or was
  cancelled around 6 to 9 October, or a trial.
- **Pinecone:** Starter or Standard. Also, a second index named `1` exists in
  the same Pinecone project and does not belong to this code.
- **Cloudflare:** plan and add-ons; the exact domain renewal price.
- **Electricity:** the real rate and the machine's real draw.

The one item that could be costing money today without anyone noticing is
Pinecone, if the account is on Standard. That is worth a look at the billing
page.

## What v2 costs to run

"v2" is the replacement being built in `src/agentpredict/`.

| Item | v2 cost | Notes |
|---|---|---|
| Paid APIs | **$0** | v2 calls no paid API: no Gemini, no Pinecone, no BallDontLie. Its sources are Wikipedia, Polymarket's free API and files already on disk (`DATA_SOURCES.md`). |
| Database | $0 | A single SQLite file on the server. |
| Language models | $0 in fees; about $0.02–0.03 a week of electricity if prose is generated | Forecasts come from statistical models. Prose, when built, runs locally (`DECISIONS.md` D-012). Measured in `research/local-inference.md`: a week of content (30 scouting reports, 15 previews, 60 news extractions) is about one hour of compute. |
| Hosting | $0 new | The same home server, already owned. |
| Cloudflare | $0 expected | Same free-plan features as v1; plan not confirmable. |
| Domain | about $0.90 a month | Unchanged. |
| Electricity | Small, partly estimated | The hourly refresh pass uses about 10 CPU-seconds (measured). Local language-model runs draw roughly 100 W above idle while they run; GPU watts are measured, CPU watts estimated because the power counters need root. The audit's whole-machine estimate above still covers the server as a whole. |
| Bandwidth | Negligible | One pass an hour: Polymarket's events API once, Wikipedia pages at most every six hours (about 30 page reads a day). |

So the honest total is **about $0.90 a month in cash plus a small share of
electricity**, the same as today.

One non-cash risk carries over. v1 was reachable 78.2% of the time over the
retained logs. One cause is fixed; the other was a Wi-Fi drop that the
container networking never recovered from. The audit suggests wired Ethernet
and a connectivity watchdog at minimum, and static hosting for public pages as
an option. It prices none of these; whether the server can be wired is a
question for the owner.

### Local models versus hosted models

From `research/local-inference.md` (list prices read on the day of the
benchmark; no hosted model was called, so hosted quality is unmeasured):

| Job | Local (`gemma4:26b-a4b-it-qat`) | Cheapest hosted tier | Mid-tier hosted |
|---|---|---|---|
| A week of content | $0.015–0.03 of electricity, 1 h | about $0.03 | about $0.50 |
| One-off backfill of 2,000 fighter profiles | $0.40–0.75, about 27–31 h | $0.34–0.67 with a batch API, under a day | about $7–13 |
| 1,000 interactive questions | not offered (11–33 s each) | about $0.23 | about $4.60 |

At this volume cost does not separate the options: local wins on having no
account or balance that can lapse, hosted on speed and probably quality.
Either way the weekly content bill is cents, so a paid tier (`PRODUCT.md`)
needs to cover interactive use, not the routine pages.

## Subscriptions the owner can let lapse once v2 is live

**Nothing has been cancelled and nothing will be without the owner's
approval.** All three already cost $0 as far as the audit could see, so against
today's spending the saving is nil; what lapsing them avoids is a return to
the $45 to $62 (or $95 to $112 with Pinecone Standard) of the original design.

| Service | What v1 used it for | State today | What the owner would do |
|---|---|---|---|
| Gemini prepaid credits | AI explanations of price moves; embeddings | Credits exhausted since 2026-10-04; feature dead | Do not top up. Check that automatic top-up is off and whether another project shares the billing account. |
| Pinecone | Storing v1's own past messages for retrieval | 7,210 entries; plan unknown | Confirm the plan. If Standard, downgrade or close. Check who owns the second index `1` before deleting anything. |
| BallDontLie | Schedule and live fight statistics | Key on the Free tier; paid data stopped 2026-10-06 | Confirm no subscription is still billing. Keep the free key if wanted. Renew only if the statistics decision in `DATA_SOURCES.md` goes that way. |

v1 keeps calling Gemini and BallDontLie, and being refused, until it is
switched off; the cutover is what ends those calls. The audit notes the
accounts themselves are free to keep.

## Funding requests

**Nothing needs funding right now.** v2 is being built, and its first
forecasts will be made, without any spend. The items below are options, ranked
by value, for when the owner wants them. None has been bought, no account has
been opened and no trial has been started.

| # | What | Cost | What it buys | Without it | Recommendation |
|---|---|---|---|---|---|
| 1 | **The Odds API, one month of a paid plan**, to download historical sportsbook odds once | $30 (20,000 credits) or $59 (100,000 credits), one month | Licensed odds from several bookmakers, including Pinnacle (the bookmaker the report treats as the sharpest reference), for about 280 UFC events since 2020-06-06. The report estimates the $30 plan covers closing prices (16,800 credits) and the $59 plan also covers opening and mid-week prices (33,600 credits). Terms allow showing, storing indefinitely and training models on the data. | The market benchmark stays as it is: one price per fight from an unnamed bookmaker (the Kaggle file, which ends March 2026 and lacks 218 fights in 2023 and 2024), plus Polymarket from April 2024. No opening prices, no sharp-bookmaker closing price, and no way to re-test our method for removing the bookmaker's margin on multi-bookmaker data. | **Worth doing, not urgent.** It is the only clean route the reports found to multi-bookmaker history. Open a free account first (500 credits a month, no cost) to confirm which bookmakers actually quote UFC cards, which the report could not verify. Then buy one month. |
| 2 | **BALLDONTLIE GOAT, one month**, to pull per-fight statistics once | $39.99 | Per-fight strike, takedown and control totals for UFC fights under a licence that allows commercial use and keeping the data after cancelling. No per-round figures and no scorecards. | Nothing is lost today. It matters only if the free mirrors stop or the owner rules them out (`DATA_SOURCES.md`, open decision). | **Hold in reserve.** Do not buy unless the statistics decision requires it. How far back its data goes is not stated, so use the 7-day trial (it requires a payment method) to check before paying. |
| 3 | **BALLDONTLIE ALL-STAR, ongoing**, for fights and rankings | $9.99 a month, or $95.90 a year | A licensed feed of fight results and current rankings. No statistics. | Results and schedule come from Wikipedia at no cost, as now. | **Not recommended.** It duplicates what is already free. |
| 4 | **BALLDONTLIE GOAT, ongoing or in event months**, for live in-fight statistics | $39.99 a month, or $383.90 a year | Statistics during a card, which no permitted free source offers. | No live statistics on fight night. | **Not recommended.** The product plan excludes live round-by-round statistics, and the audit found this is what v1 paid for and almost nobody used. |

Assumptions to check before approving item 1: the credit estimates are the
researcher's own arithmetic and the service was never called; history is on
paid plans only; and whether a plan can be cancelled after one month is not
stated in the report.

Considered in the reports and **not** being requested:

- Olivier Sports Data, a one-off $159 file of historical odds: vendor
  unverified.
- Sportradar's official UFC feed: quote only; a third-party estimate of EUR
  1,300 or more a month, not verified.
- A licensed news feed for richer written context: no price found; the product
  plan excludes news.
- Tapology's official API: worth an enquiry for early bout announcements;
  pricing not found.
- Written confirmation from Polymarket that its prices may be shown: free to
  ask, and needed before the site earns money.

## Cost principles

1. **No spend without the owner's approval.** No paid API, subscription or
   upgrade, and no sign-up or trial on the owner's behalf. Requests are logged
   on this page first.
2. **Free and self-hosted first.** A paid source is considered only when no
   permitted free source supplies the same thing.
3. **Every request states a measurable benefit**: what it buys, what happens
   without it, and how we will know it was worth it.
4. **Paid features pay for themselves.** Better data or frontier-model usage
   is welcome when revenue from the people using it covers it, with a hard cap
   so a busy month cannot produce a bill (`PRODUCT.md`, "Supporter tier").

Two lessons from the v1 audit sit behind these. Its paid features lapsed for
two months while its health check stayed green, and it never logged its Gemini
usage, so what it really cost can no longer be measured.
