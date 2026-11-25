# Experiments

Every modeling claim on the site traces back to an entry here. Entries are
append-only and keep unfavourable results. Unless stated otherwise:

- **Data:** our normalized database (`data/agentpredict.sqlite`), UFC bouts
  1994-03-11 onward.
- **Protocol:** strictly chronological. A forecast for a bout may use only
  information dated before that bout. Rating systems are scored
  predict-then-update; fitted models are re-fit on an expanding window.
- **Scored set:** bouts with a winner (draws and no-contests still update
  state but are not scored), from 2010-01-01 to give ratings a burn-in.
- **Metrics:** log loss and Brier score (lower is better; a coin flip scores
  0.6931 / 0.2500), accuracy, calibration slope (1.0 is ideal; below 1 means
  over-confident). Intervals are 95% event-clustered bootstrap.
- **Symmetry:** fighter A is the source's first-listed (red) corner, which is
  usually the favourite. Models must not use listing order; "pick fighter A"
  is reported as a naive baseline precisely because it is so strong.

## E-001 — Plain Elo on results only (2026-12-05)

**Question.** How far does the simplest possible rating system get using
nothing but who beat whom in the UFC?

**Setup.** `agentpredict.ratings.elo`, initial 1500, scale 400, no method or
layoff adjustments; a sweep over K and the newcomer K-boost. 9,013 bouts
rated, 7,606 scored (2010 onward). Bootstrap data: the name-resolved CSV
bootstrap (see DATA_SOURCES.md), so ~50 bouts involve heuristically
disambiguated fighters.

| Forecaster | Accuracy | Log loss | Brier | Calib. slope |
|---|---|---|---|---|
| Coin flip | 0.5000 | 0.6931 | 0.2500 | — |
| Constant base rate for fighter A (57.9%) | 0.5788 | 0.6807 | — | — |
| Always pick fighter A (red corner) | 0.5788 | — | — | — |
| Elo K=24 | 0.5551 | 0.6860 | 0.2465 | 1.16 |
| Elo K=40 | 0.5563 | 0.6836 | 0.2453 | 0.83 |
| Elo K=64 | 0.5578 | 0.6821 | 0.2446 | 0.63 |
| Elo K=96 | 0.5615 | 0.6832 | 0.2449 | 0.50 |
| Elo K=40, newcomer boost 1.0 | 0.5594 | 0.6808 | 0.2440 | 0.70 |
| Elo K=60, newcomer boost 2.0 | 0.5648 | 0.6854 | 0.2459 | 0.45 |
| Elo K=80, newcomer boost 2.0 | 0.5678 | 0.6940 | 0.2491 | 0.37 |

**Findings.**

1. Results-only Elo is a weak forecaster here: about 56% accuracy and a log
   loss only ~0.01 better than a coin flip. Fighters enter the UFC with long
   records elsewhere that this system cannot see, and each fights only two or
   three times a year, so ratings never accumulate much evidence.
2. Raising K buys accuracy at the cost of calibration (slope 0.37 at K=80):
   the ratings become too extreme. Accuracy alone would have picked the worst
   probabilistic forecaster in the table.
3. **The corner assignment alone beats every Elo variant** (57.9%). Listing
   order is real pre-fight information (promoters put the favourite in the
   red corner), which is exactly why it must be kept out of the features of
   any model we want to call skilful.

**Decision.** Elo is kept as a feature and as a transparent ranking, not as
the forecast. Next: opponent-adjusted performance features, age and layoff,
and a market baseline to measure against.

---

## Protocol from E-002 on (2026-12-06)

E-001 was run before there was a held-out period and scored bouts through
2026. Nothing from it was reused except the Elo code. Everything below follows
a stricter protocol, fixed in `agentpredict.modeling.lineup` before any
result was looked at:

- **Development window:** bouts before 2025-01-01. Every feature,
  hyper-parameter and model choice in E-002 to E-007, E-009 and E-010 was
  made on these bouts only; the research script does not even load later
  ones. Scored set: the 6,035 bouts with a winner from 2012-01-01 to
  2024-12-14 (523 events).
- **Blind test:** 2025-01-01 to 2026-11-21 (1,026 bouts with a winner, 83
  events). Scored once, after the production model, the comparison models and
  the method model were frozen and committed (E-008).
- **Walk-forward:** models are re-fitted on 1 January of each year on every
  earlier bout with a winner, and forecast that calendar year. The first fit
  is for 2008, so second-level models (calibration, stacking) are themselves
  fitted only on out-of-sample forecasts from earlier years.
- **Intervals:** 95% percentile bootstrap, resampling whole events (bouts on
  one card share judges, altitude, and news). Comparisons between two
  forecasters are paired differences on the bouts both cover, never two
  numbers from different sets of bouts. Δ is always "row minus reference";
  negative log loss differences are better.
- **Reproduce:** `uv run python research/modeling/experiments.py <name>`
  with `<name>` given in each entry. `report --blind` reproduces E-008.

## E-002 — The market benchmark: closing moneylines (2026-12-06)

**Question.** How good is the betting market on our bouts, and how should the
bookmaker's margin be removed before we compare ourselves with it?

**Setup.** `ap load-odds` joins the Kaggle "Ultimate UFC Dataset" (mdabbert,
CC BY 4.0, moneylines compiled from bestfightodds.com) to our fights by event
date (±1 day) and normalised names in either order. Only names, date and the
two prices are read; the file's own statistics are known to contain future
information and are never touched. Experiment: `market`.

| | Rows |
|---|---|
| Rows in the file | 7,177 |
| Without a price | 253 |
| Priced | 6,924 |
| Joined to one of our fights | 6,922 (99.97%): 6,650 exact names, 177 close spellings of both names, 95 on one name plus the date |
| Not joined | 2 (Borella–Maverick 2020-06-27, Hall–Souza 2020-05-09: bouts that were cancelled) |
| File's winner disagrees with ours | 2 (Davis–Jones, Martin–Jandiroba; the file is wrong in both, our source is the official result) |
| Dropped: the two prices imply a total outside 100%–112% | 25 |
| Usable prices | 6,897, from 2010-03-21 to 2026-03-28 |

Removing the margin, on the 5,770 priced bouts with a winner in the scored
development window:

| Method | Log loss | Brier | Accuracy | Calib. slope | Δ log loss vs proportional |
|---|---|---|---|---|---|
| Proportional | 0.6106 | 0.2115 | 0.6610 | 1.076 | — |
| Shin | 0.6100 | 0.2113 | 0.6610 | 1.032 | −0.0006 (−0.0010 to −0.0002) |
| Power | 0.6098 | 0.2113 | 0.6610 | 1.009 | −0.0009 (−0.0014 to −0.0003) |

The market, power method, by year (bouts with a winner):

| Year | n | Favourite won | Log loss | | Year | n | Favourite won | Log loss |
|---|---|---|---|---|---|---|---|---|
| 2010 | 210 | 0.621 | 0.6419 | | 2018 | 469 | 0.645 | 0.5978 |
| 2011 | 295 | 0.686 | 0.5905 | | 2019 | 506 | 0.635 | 0.6308 |
| 2012 | 333 | 0.668 | 0.6076 | | 2020 | 442 | 0.655 | 0.6188 |
| 2013 | 376 | 0.689 | 0.5884 | | 2021 | 489 | 0.643 | 0.6282 |
| 2014 | 494 | 0.680 | 0.6020 | | 2022 | 486 | 0.680 | 0.6004 |
| 2015 | 464 | 0.610 | 0.6352 | | 2023 | 408 | 0.702 | 0.5813 |
| 2016 | 483 | 0.630 | 0.6220 | | 2024 | 380 | 0.700 | 0.5889 |
| 2017 | 440 | 0.677 | 0.6121 | | | | | |

**Findings.**

1. The market's log loss on 2012–2024 is **0.6098 (0.5999 to 0.6193)**, Brier
   0.2113, and its favourite wins 66.1% of the time. That is the number to
   beat, and it is 0.083 below a coin flip.
2. The power method is the best-calibrated way to remove the margin (slope
   1.009 against 1.076 for the usual proportional split) and scores slightly
   but measurably better. It is our default. The choice moves the benchmark
   by less than 0.001.
3. The market is well calibrated across its whole range (favourites priced
   at 65–70% won 67.7%; at 80–85%, 83.1%). There is no favourite–longshot
   bias large enough to exploit by recalibrating it (see the blend test in
   E-007).
4. The market's difficulty varies by year from 0.581 to 0.635. Any model
   scored on a single year must be compared with the market on the same
   bouts, not with a long-run figure.

**Caveats.** The prices are "closing-range" lines from one compiled file:
they carry no timestamp, so we cannot verify that each is the true closing
price, and a true closing line would be at least as sharp. 265 of the 6,035
scored development bouts (4.4%) have no usable price. The stored rows keep
the raw American prices (`historical_moneylines`), so the de-vig method can
be changed without reloading.

**Decision.** `market/close` = power-method probability from this file. Every
model below is compared with it on the bouts it covers.

## E-003 — Rating systems: Elo, Glicko, and a performance rating (2026-12-06)

**Question.** How much can a rating system get from UFC results, which
design choices matter, and does rating *how the bout went* beat rating *who
won*?

**Setup.** Predict-then-update over all bouts; scored on the 6,035
development bouts. Experiments: `ratings`, `performance`.

| Rating system (selected rows; the script prints all 30) | Log loss | Brier | Accuracy | Calib. slope |
|---|---|---|---|---|
| Elo K=40 (the E-001 design) | 0.6835 | 0.2453 | 0.5573 | 0.84 |
| Elo K=48, newcomer boost 1.0 | 0.6804 | 0.2438 | 0.5627 | 0.63 |
| … finishes count ×1.4 | 0.6797 | 0.2434 | 0.5630 | 0.59 |
| … decisions count as fractional wins instead | 0.6767 | 0.2419 | 0.5739 | 0.85 |
| … and ratings regress 20%/year toward 1500 while idle | 0.6753 | 0.2412 | 0.5793 | 0.95 |
| **Elo K=56, boost 1.0, fractional decisions, idle regression (`model/elo`)** | 0.6742 | 0.2407 | 0.5814 | 0.86 |
| Same with K=64 | 0.6736 | 0.2404 | 0.5831 | 0.79 |
| Glicko RD₀=200, no drift | 0.6818 | 0.2444 | 0.5584 | 0.53 |
| Glicko RD₀=200, drift 4/day | 0.6806 | 0.2438 | 0.5657 | 0.54 |
| **Glicko RD₀=200, drift 4/day, fractional decisions (`model/glicko`)** | 0.6746 | 0.2410 | 0.5787 | 0.73 |
| Glicko RD₀=160 / 250, same otherwise | 0.6759 / 0.6749 | 0.2415 / 0.2411 | 0.5746 / 0.5787 | 0.79 / 0.65 |

"Fractional decisions": the winner of a unanimous decision scores 0.91, of a
majority decision 0.61, of a split decision 0.55 (FightMatrix's published
values, not tuned by us); a finish scores 1.

The performance rating is an Elo whose "result" is a blend of who won and a
*performance score*: the probability that a fighter with this bout's
statistical edge (share of significant strikes, knockdowns, control time,
takedowns, submission attempts, share of head strikes) won it. The six
weights were fitted once on the 1,228 bouts before 2010 that have statistics
and then frozen, so no scored bout influenced them. On the 6,580 later bouts
with statistics the score names the winner 86.4% of the time (log loss
0.333) — a description of the fight, not a forecast.

| Performance rating as a forecaster | Log loss | Brier | Accuracy | Calib. slope |
|---|---|---|---|---|
| K=80, 100% result (ordinary Elo with idle regression, no fractional decisions) | 0.6807 | 0.2437 | 0.5702 | 0.52 |
| K=80, 60% result | 0.6686 | 0.2381 | 0.5916 | 0.81 |
| **K=80, 30% result (the `perf` input)** | 0.6646 | 0.2361 | 0.5974 | 0.94 |
| K=80, 0% result | 0.6647 | 0.2361 | 0.5998 | 0.91 |
| K=110, 30% result | 0.6639 | 0.2357 | 0.6007 | 0.76 |

**Findings.**

1. **No results-only rating gets below 0.673.** The best is only 0.020
   better than a coin flip (0.6931) and 0.064 behind the market. Thirty
   variants span 0.6736 to 0.6867; tuning a rating system is not where the
   skill is.
2. Two design choices are worth having: treating a split decision as nearly
   a draw (−0.004) and pulling idle fighters back toward the mean (−0.001 to
   −0.002). A finish bonus is worth less than either.
3. Glicko's uncertainty tracking buys nothing as a forecaster (0.6746
   against Elo's 0.6742). Its RD is still useful to *show* how little we know
   about a fighter, so Glicko is the display rating.
4. **Rating how the bout went is the largest single gain in this entry:**
   0.6646 against 0.6742 for the best results-only Elo. A fighter who was
   out-struck and out-grappled but won a split decision should not gain what
   the scorecards gave him. Dropping the result entirely (0% share) scores
   the same as keeping 30% of it.
5. K=64 Elo and K=110 performance rating each score 0.0006–0.0007 better
   than the settings we kept and are visibly worse calibrated. Differences of
   that size are far inside the noise (the interval on any one of these log
   losses is about ±0.005); we kept the better-calibrated settings rather
   than chase the fourth decimal.

**Decision.** `model/elo` and `model/glicko` are the rating baselines.
Glicko (RD₀ 200, drift 4/day, fractional decisions) is the rating the site
displays. The performance rating becomes a model input.
