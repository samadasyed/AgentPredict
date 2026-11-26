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

## E-004 — Which features earn their place (2026-12-06)

**Question.** Of everything we can compute about two fighters before a bout,
what actually improves the forecast?

**Setup.** `agentpredict.modeling.features` makes one chronological pass and,
for each bout, emits 93 per-fighter quantities computed from strictly earlier
days (a whole day's features are emitted before any of that day's results
are applied). The model sees only **differences** (fighter A minus fighter
B) plus 4 interaction terms: 97 inputs, each of which changes sign if the
fighters are swapped. The model is a ridge-penalised logistic regression
with **no intercept**, so P(A beats B) = 1 − P(B beats A) exactly and listing
order cannot be learned. Rates (strikes per minute, takedown accuracy, …)
are shrunk toward the running average of the bout's division, worth three
typical bouts of evidence, so a one-bout fighter does not look extreme.
Three versions of every rate: career, recency-weighted (two-year half-life),
and opponent-adjusted (how much more the fighter did than that opponent
usually allows). A fighter with no UFC bout has `debut = 1` and division-
average rates. Experiment: `families`. All rows are walk-forward on the
6,035 development bouts.

Each family on its own (ridge strength 100):

| Family (inputs) | Log loss | Accuracy | | Family (inputs) | Log loss | Accuracy |
|---|---|---|---|---|---|---|
| Performance rating (1) | 0.6650 | 0.5974 | | Form: streak, weighted form, last result (3) | 0.6835 | 0.5543 |
| Recent rates (22) | 0.6688 | 0.5911 | | Experience (6) | 0.6844 | 0.5587 |
| Opponent-adjusted rates (14) | 0.6704 | 0.5803 | | Reach and height (2) | 0.6918 | 0.5147 |
| Career rates (22) | 0.6707 | 0.5889 | | Layoff (2) | 0.6929 | 0.5133 |
| Interactions (4) | 0.6740 | 0.5881 | | Strength of schedule (2) | 0.6930 | 0.5257 |
| Elo, Glicko, RD (3) | 0.6756 | 0.5710 | | Stance (2) | 0.6933 | 0.5071 |
| Win/finish record (9) | 0.6791 | 0.5635 | | Weight-class move (2) | 0.6936 | 0.4979 |
| Age (3) | 0.6806 | 0.5693 | | *Coin flip* | *0.6931* | *0.5000* |

All 97 inputs together, and what happens when one family is removed
(reference: all inputs at the best ridge strength, 300 → 0.6483):

| Removed family | Δ log loss (95% CI) | | Removed family | Δ log loss (95% CI) |
|---|---|---|---|---|
| Age | **+0.0016 (+0.0007 to +0.0025)** | | Reach and height | +0.0002 (−0.0003 to +0.0008) |
| Experience | +0.0008 (−0.0001 to +0.0018) | | Career rates | −0.0000 (−0.0004 to +0.0004) |
| Interactions | +0.0006 (−0.0004 to +0.0016) | | Stance | −0.0000 (−0.0007 to +0.0008) |
| Elo, Glicko, RD | +0.0005 (−0.0001 to +0.0010) | | Form | −0.0001 (−0.0002 to −0.0000) |
| Performance rating | +0.0005 (+0.0000 to +0.0010) | | Layoff | −0.0001 (−0.0009 to +0.0005) |
| Recent rates | +0.0005 (−0.0001 to +0.0011) | | Opponent-adjusted rates | −0.0001 (−0.0008 to +0.0007) |
| Win/finish record | +0.0004 (−0.0004 to +0.0011) | | Weight-class move | −0.0005 (−0.0010 to +0.0001) |
| Strength of schedule | +0.0004 (−0.0004 to +0.0012) | | | |

Compact sets against all 97 inputs:

| Inputs | Log loss | Accuracy | Calib. slope | Δ log loss vs all 97 |
|---|---|---|---|---|
| All 97, ridge 300 | 0.6483 | 0.6205 | 0.97 | — |
| Core (ratings, performance, experience, age, reach/height) + 22 recent rates + interactions (41) | 0.6474 | 0.6244 | 0.97 | −0.0009 (−0.0030 to +0.0013) |
| **Production: core + 14 recent rates (29)** | **0.6475** | **0.6254** | **1.01** | −0.0007 (−0.0032 to +0.0017) |
| Production with career instead of recent rates | 0.6484 | 0.6244 | 0.99 | +0.0001 (−0.0022 to +0.0024) |
| Production with opponent-adjusted instead of recent rates | 0.6493 | 0.6234 | 0.97 | +0.0010 (−0.0013 to +0.0033) |

Dropping single inputs from the production set: removing age costs
**+0.0037 (+0.0019 to +0.0054)**, by far the most; the performance rating
+0.0012 (+0.0002 to +0.0023); takedowns landed per 15 minutes +0.0011
(−0.0000 to +0.0023). Glicko, takedowns conceded and takedown accuracy are
each worth +0.0005 to +0.0006 with intervals that just exclude zero. No other
input is worth more than 0.0007 and almost all of their intervals include
zero. Removing Elo, the squared-age term, strikes landed per minute, or
either knockdown rate changes nothing (|Δ| ≤ 0.0002).

**Findings.**

1. **The whole feature set is worth 0.027 of log loss over the best Elo**
   (0.6475 against 0.6742), and most of it comes from three things: how past
   bouts went (performance rating and in-fight rates), **age**, and the
   ratings. Age is the single most valuable input and nothing substitutes
   for it.
2. **Most of what MMA folklore cares about did not survive.** Layoff length,
   stance (southpaw, switch), moving up or down a division and strength of
   schedule are no better than a coin flip on their own. Win streaks and
   form, the win/finish record and knockout-loss history carry a little on
   their own and add nothing once the ratings and rates are present. None of
   these is in the production model.
3. Opponent-adjusting the rates — the feature we expected most from — is
   *not* better than plain recency-weighted rates (0.6493 against 0.6475 in
   the production set, +0.0010 with an interval spanning zero), and adding it
   on top changes nothing. The performance rating already carries opponent
   strength.
4. Recent, career and opponent-adjusted rates are interchangeable to within
   0.002. We kept the recency-weighted ones (best point estimate, and they
   track a fighter who has changed).
5. A 29-input model scores the same as the 97-input one. We ship the small
   one: fewer ways to be wrong, and an explanation a reader can follow.
6. Also tried and dropped: position on the card (main event, main card,
   prelim) as a feature — no change beyond ±0.001 — and it would have been a
   backdoor for the promoter's opinion in any case.

**A leak we caught.** An "attribute missing" indicator (no reach, no date of
birth on file) looked predictive. It is not pre-fight information: profile
completeness is as of *today*, and fighters whose UFC careers ended quickly
are the ones with incomplete profiles (reach is missing for 757 of 2,787
fighters, date of birth for 186). The indicators were removed; where either
fighter's attribute is missing the difference is set to zero and nothing
else is told to the model. The only missingness flag kept is `debut` (no
earlier UFC bout), which is known before the bout by construction.

**Decision.** The production inputs are the 29 listed in
`agentpredict.modeling.lineup.FEATURE_GROUPS`; ridge strength 100.

## E-005 — Settings that turned out not to matter (2026-12-06)

**Question.** How sensitive is the production model to the knobs we had to
set?

**Setup.** One change at a time against the production model (0.6475);
experiment `settings`.

| Variant | Log loss | Calib. slope | Δ log loss vs production (95% CI) |
|---|---|---|---|
| Ridge strength 30 (production: 100) | 0.6474 | 0.94 | −0.0002 (−0.0010 to +0.0006) |
| Ridge strength 300 | 0.6487 | 1.11 | +0.0012 (+0.0002 to +0.0021) |
| Shrinkage prior worth 1 bout (production: 3) | 0.6476 | 1.00 | +0.0001 (−0.0006 to +0.0007) |
| Shrinkage prior worth 8 bouts | 0.6477 | 1.01 | +0.0001 (−0.0004 to +0.0007) |
| Recent-rate half-life 1 year (production: 2) | 0.6479 | 1.01 | +0.0003 (−0.0003 to +0.0010) |
| Recent-rate half-life 4 years | 0.6477 | 1.00 | +0.0002 (−0.0003 to +0.0007) |
| Training labels softened 25% toward the performance score | 0.6477 | 1.06 | +0.0002 (−0.0003 to +0.0007) |
| … 50% | 0.6483 | 1.11 | +0.0008 (−0.0002 to +0.0017) |
| … 100% | 0.6502 | 1.19 | +0.0027 (+0.0008 to +0.0045) |
| Old training bouts down-weighted, half-life 4 years | 0.6477 | 1.07 | +0.0002 (−0.0010 to +0.0014) |
| … half-life 8 years | 0.6474 | 1.04 | −0.0002 (−0.0009 to +0.0006) |
| Train only on bouts from 2001 / from 2005 | 0.6476 / 0.6476 | 1.01 / 1.00 | +0.0001 / +0.0000 (both spanning zero) |
| Re-fit every 3 months / every 6 months (production: 12) | 0.6474 / 0.6473 | 1.00 / 1.00 | −0.0002 / −0.0002 (both spanning zero) |

**Findings.** Nothing here moves the score by more than 0.0003 except two
things that make it worse: too much regularisation, and training on the
performance score instead of the result. In particular, re-fitting more often
than once a year buys nothing, and neither does forgetting old bouts.

**Decision.** Keep the simplest setting in every row: ridge 100, prior worth
3 bouts, two-year half-life, hard labels, all history equally weighted,
yearly re-fit.

## E-006 — Model class, calibration and stacking (2026-12-06)

**Question.** Does a non-linear model, a calibration step, or a stack beat
the plain logistic regression?

**Setup.** Experiment `models`. The gradient-boosted model (LightGBM) is
trained on both orientations of every bout and its forecast is half the
difference of the two orientations' scores, which makes it exactly
antisymmetric whatever the trees learned; it sees all 97 inputs plus 8
symmetric context features (division, gender, five rounds, title, both
fighters' average experience and age, …) that a linear model cannot use.
"+cal" is a one-parameter slope on the log-odds; the stack is a no-intercept
logistic regression on the members' log-odds. Both are fitted each year on
earlier years' out-of-sample forecasts only.

| Model | Log loss | Accuracy | Calib. slope | Δ log loss vs production (95% CI) |
|---|---|---|---|---|
| `model/elo` | 0.6742 | 0.5814 | 0.86 | +0.0267 (+0.0207 to +0.0322) |
| `model/glicko` | 0.6746 | 0.5787 | 0.73 | +0.0271 (+0.0209 to +0.0333) |
| **`model/logistic-v1` (production)** | **0.6475** | **0.6254** | **1.01** | — |
| Logistic, all 97 inputs | 0.6483 | 0.6205 | 0.97 | +0.0007 (−0.0017 to +0.0032) |
| `model/gbm` (300 trees) | 0.6505 | 0.6176 | 0.91 | +0.0030 (−0.0001 to +0.0062) |
| GBM, 600 two-leaf trees | 0.6501 | 0.6202 | 0.98 | +0.0026 (−0.0003 to +0.0055) |
| GBM, 500 trees of depth 4 | 0.6499 | 0.6183 | 0.89 | +0.0023 (−0.0009 to +0.0056) |
| GBM, production inputs only | 0.6505 | 0.6146 | 0.93 | +0.0030 (+0.0006 to +0.0054) |
| GBM, two other seeds | 0.6503 / 0.6505 | 0.6183 / 0.6187 | 0.92 / 0.91 | +0.0028 / +0.0030 |
| `model/logistic-v1+cal` | 0.6478 | 0.6254 | 1.04 | +0.0003 (−0.0001 to +0.0007) |
| `model/gbm` + cal | 0.6518 | 0.6176 | 1.14 | +0.0043 (+0.0015 to +0.0070) |
| `model/stack` (logistic + GBM) | 0.6473 | 0.6260 | 1.07 | −0.0003 (−0.0013 to +0.0007) |
| Stack of logistic + GBM + Glicko | 0.6473 | 0.6268 | 1.06 | −0.0002 (−0.0014 to +0.0010) |
| Plain average of logistic and GBM log-odds | 0.6470 | 0.6242 | 1.01 | −0.0005 (−0.0020 to +0.0011) |

**Findings.**

1. **Gradient boosting is not better than logistic regression here; every
   variant is 0.002–0.003 worse.** With a few thousand training bouts and a
   signal this weak there is no non-linear structure for trees to find that
   survives out of sample.
2. **The logistic model needs no calibration step.** Its out-of-sample
   calibration slope is 1.005 (0.909 to 1.097) and its expected calibration
   error 0.0135; the fitted correction settles at 1.00–1.01 from 2019 on and
   makes the score 0.0003 worse. Ridge regularisation chosen by log loss is
   already the calibration.
3. Stacking or averaging the two gains at most 0.0005, with intervals
   comfortably spanning zero, for double the machinery and no additive
   explanation.

**Decision.** Ship the plain logistic regression: no calibrator, no stack.
`model/gbm` and `model/stack` stay in the backtest as comparison rows so the
choice can be re-examined as data accumulates.

## E-007 — The production model against the market, development window (2026-12-06)

**Question.** How far is the frozen production model from the closing line,
where is the gap, and does the model know anything the market does not?

**Setup.** `model/logistic-v1`: ridge logistic regression (strength 100, no
intercept, no calibrator) on 29 differences, re-fitted each 1 January.
Experiment `report`. Naive baselines, each using only pre-bout information:
*corner* = always fighter A (the first-listed, red corner) at A's win rate
over the previous 400 bouts; *younger* = the younger fighter at 55%;
*veteran* = the fighter with more UFC bouts at 55%.

All 6,035 scored development bouts (2012-01-01 to 2024-12-14, 523 events;
the market row covers the 5,770 with a price):

| Forecaster | Log loss | Brier | Accuracy | Calib. slope |
|---|---|---|---|---|
| Coin flip | 0.6931 | 0.2500 | 0.5000 | — |
| Always fighter A (corner) | 0.6806 (0.6757 to 0.6850) | 0.2438 | 0.5813 (0.5687 to 0.5950) | — |
| Younger fighter | 0.6843 (0.6818 to 0.6867) | 0.2456 | 0.5693 (0.5570 to 0.5814) | — |
| More UFC bouts | 0.6970 (0.6945 to 0.6995) | 0.2519 | 0.5027 (0.4904 to 0.5147) | — |
| `model/elo` | 0.6742 (0.6699 to 0.6787) | 0.2407 (0.2387 to 0.2429) | 0.5814 (0.5694 to 0.5935) | 0.86 (0.72 to 1.01) |
| `model/glicko` | 0.6746 (0.6695 to 0.6797) | 0.2410 (0.2385 to 0.2434) | 0.5787 (0.5662 to 0.5899) | 0.73 (0.61 to 0.86) |
| `model/gbm` | 0.6505 (0.6433 to 0.6583) | 0.2294 (0.2260 to 0.2330) | 0.6176 (0.6037 to 0.6305) | 0.91 (0.81 to 1.00) |
| `model/stack` | 0.6473 (0.6407 to 0.6539) | 0.2280 (0.2249 to 0.2311) | 0.6260 (0.6137 to 0.6378) | 1.07 (0.96 to 1.17) |
| **`model/logistic-v1`** | **0.6475 (0.6409 to 0.6543)** | **0.2281 (0.2250 to 0.2313)** | **0.6254 (0.6124 to 0.6372)** | **1.005 (0.909 to 1.097)** |
| `market/close` (5,770 bouts) | 0.6098 (0.5999 to 0.6193) | 0.2113 (0.2069 to 0.2155) | 0.6610 (0.6487 to 0.6729) | 1.009 (0.937 to 1.087) |

Paired, on the 5,770 priced bouts (row minus market):

| Forecaster | Log loss | Δ log loss vs market | Δ Brier | Δ accuracy |
|---|---|---|---|---|
| Always fighter A | 0.6803 | +0.0705 (+0.0613 to +0.0800) | +0.0323 | −0.0789 (−0.0943 to −0.0630) |
| `model/elo` | 0.6745 | +0.0647 (+0.0563 to +0.0732) | +0.0296 | −0.0800 (−0.0943 to −0.0660) |
| `model/gbm` | 0.6500 | +0.0402 (+0.0314 to +0.0486) | +0.0179 | −0.0418 (−0.0563 to −0.0275) |
| `model/stack` | 0.6469 | +0.0371 (+0.0289 to +0.0448) | +0.0165 | −0.0338 (−0.0471 to −0.0203) |
| **`model/logistic-v1`** | 0.6472 | **+0.0375 (+0.0294 to +0.0454)** | +0.0167 (+0.0130 to +0.0202) | −0.0347 (−0.0484 to −0.0209) |

**The blend test.** Each year, a two-weight logistic regression of the
outcome on the market's log-odds and the model's log-odds is fitted on all
earlier priced bouts and applied to that year. The control is the market
with only its own slope refitted the same way: a blend has to beat *that*
to show the model adds information rather than merely fixing the market's
calibration.

| Forecaster (5,770 bouts) | Log loss | Accuracy | Δ log loss (95% CI) |
|---|---|---|---|
| Market | 0.6098 | 0.6610 | — |
| Market, slope refitted | 0.6099 | 0.6610 | +0.0001 (−0.0003 to +0.0005) vs market |
| Market + model blend | 0.6077 | 0.6662 | **−0.0020 (−0.0039 to −0.0002)** vs market; **−0.0021 (−0.0039 to −0.0003)** vs refitted market |

The fitted weights are stable: 0.87–0.98 on the market's log-odds and
0.26–0.36 on the model's, in every year from 2012 to 2024.

**Where the gap is** (production model minus market, priced bouts):

| Segment | n | Model log loss | Market log loss | Δ log loss (95% CI) | Model / market accuracy |
|---|---|---|---|---|---|
| Both fighters making their UFC debut | 265 | 0.6833 | 0.5831 | +0.1001 (+0.0623 to +0.1379) | 0.558 / 0.717 |
| One fighter debuting | 997 | 0.6459 | 0.5663 | +0.0797 (+0.0566 to +0.1003) | 0.625 / 0.700 |
| Both with 1+ bouts, one under 5 | 2,699 | 0.6508 | 0.6248 | +0.0260 (+0.0144 to +0.0384) | 0.623 / 0.644 |
| Both with 5+ UFC bouts | 1,809 | 0.6372 | 0.6152 | +0.0221 (+0.0094 to +0.0342) | 0.642 / 0.657 |
| Market favourite 80%+ | 660 | 0.5047 | 0.3945 | +0.1102 (+0.0784 to +0.1403) | 0.812 / 0.862 |
| Market favourite 70–80% | 1,311 | 0.6110 | 0.5482 | +0.0628 (+0.0445 to +0.0805) | 0.703 / 0.757 |
| Market favourite 65–70% | 946 | 0.6587 | 0.6286 | +0.0301 (+0.0101 to +0.0472) | 0.631 / 0.677 |
| Market favourite 60–65% | 1,017 | 0.6805 | 0.6702 | +0.0103 (−0.0071 to +0.0269) | 0.565 / 0.603 |
| Market favourite 55–60% | 991 | 0.7119 | 0.6839 | +0.0280 (+0.0137 to +0.0424) | 0.517 / 0.568 |
| Market favourite 50–55% | 845 | 0.6859 | 0.6926 | −0.0067 (−0.0214 to +0.0079) | 0.560 / 0.516 |
| Title fights | 229 | 0.5822 | 0.5764 | +0.0058 (−0.0311 to +0.0419) | 0.677 / 0.688 |
| Scheduled for five rounds | 565 | 0.6397 | 0.6167 | +0.0231 (−0.0018 to +0.0470) | 0.627 / 0.638 |
| Three-round bouts | 5,205 | 0.6480 | 0.6090 | +0.0390 (+0.0305 to +0.0477) | 0.626 / 0.664 |
| Women | 739 | 0.6564 | 0.6109 | +0.0455 (+0.0243 to +0.0661) | 0.621 / 0.656 |
| Men | 5,031 | 0.6459 | 0.6096 | +0.0363 (+0.0276 to +0.0450) | 0.627 / 0.662 |
| Model and market pick the same fighter | 4,192 | 0.6194 | 0.5844 | +0.0350 (+0.0282 to +0.0419) | 0.697 / 0.698 |
| Model and market pick different fighters | 1,578 | 0.7211 | 0.6770 | +0.0440 (+0.0209 to +0.0657) | 0.439 / 0.564 |

By division the gap ranges from +0.0200 (heavyweight, −0.0072 to +0.0463)
to +0.0520 (flyweight) across the twelve regular divisions, with overlapping
intervals (catch-weight bouts, n = 56: +0.099); by year from +0.0180 (2015)
to +0.0605 (2013), with no steady trend. The script prints both tables.

Calibration of the production model (all 6,035 bouts, from the favourite's
side):

| Forecast | n | Mean forecast | Favourite won |
|---|---|---|---|
| 50–55% | 1,682 | 0.524 | 0.548 |
| 55–60% | 1,406 | 0.574 | 0.576 |
| 60–65% | 1,172 | 0.624 | 0.642 |
| 65–70% | 815 | 0.673 | 0.685 |
| 70–75% | 519 | 0.723 | 0.732 |
| 75–80% | 288 | 0.772 | 0.774 |
| 80–85% | 112 | 0.822 | 0.812 |
| 85%+ | 41 | 0.872 | 0.951 |

**Findings.**

1. **The model does not beat the closing line and is not close to doing
   so.** On the same 5,770 bouts it is 0.0375 (0.0294 to 0.0454) worse in
   log loss and picks the winner 3.5 points less often (62.6% against
   66.1%). It covers 55% of the distance from a coin flip to the market in
   log loss (0.0459 of 0.0834); Elo covers 22%.
2. **It is honest about what it knows.** Calibration slope 1.005, expected
   calibration error 0.0135 (0.0094 to 0.0287): when it says 70–75% the
   favourite wins 73.2%. It is less *sharp* than the market, not less
   truthful: its favourites average 61.2% against the market's 66.3%.
3. **When the two disagree, believe the market.** They pick different
   fighters in 27% of priced bouts, and there the market is right 56.4% of
   the time and the model 43.9%.
4. **The gap is concentrated where the model is blind by design.** For
   debutants it has only age, reach and height, while the market knows the
   pre-UFC record, the camp and the tape: +0.080 with one debutant, +0.100
   with two (where the model is barely better than a coin flip and the
   market gets 71.7% right). And on the market's heavy favourites (70%+),
   which the market identifies from information the model does not have, the
   gap is +0.063 to +0.110. Between experienced fighters the gap is +0.022,
   and in title fights it is not distinguishable from zero (+0.006, −0.031
   to +0.042, n = 229).
5. **The model does carry a little information the market's price does
   not.** Adding it to the market improves the market's log loss by 0.0020
   (0.0002 to 0.0039), and by 0.0021 (0.0003 to 0.0039) over the market with
   its own calibration refitted. The effect is small — about 2% of the
   market's edge over a coin flip — and the interval nearly reaches zero. The
   blind test (E-008) is the check on whether it is real.
6. The model gives fighter A 53.1% on average; fighter A actually wins
   58.1%. That five-point difference is the information in the corner
   assignment, which the model is built not to see.

**Decision.** `model/logistic-v1` is the production model. The site must
present it as a transparent, calibrated baseline that trails the market by a
stated margin, never as a tipster. The market-plus-model blend is the better
*forecast* wherever a price exists, and is a candidate for a later
experiment; it is not shipped here.

## E-008 — The blind test, 2025-01-01 to 2026-11-21 (2026-12-06)

**Question.** Do the development-window conclusions hold on bouts that
played no part in any choice?

**Setup.** Run once (`report --blind`), on a clean working tree, after the
production model, the comparison models, the walk-forward calendar and the
method model had been frozen and committed. Models were fitted on 2025-01-01 (on bouts before
2025) and on 2026-01-01 (on bouts before 2026), as in the walk-forward. 1,026
bouts with a winner, 83 events; 603 of them (51 events, through 2026-03-28,
where the odds file ends) have a usable market price.

All 1,026 blind bouts:

| Forecaster | Log loss | Brier | Accuracy | Calib. slope |
|---|---|---|---|---|
| Coin flip | 0.6931 | 0.2500 | 0.5000 | — |
| Always fighter A (corner) | 0.6891 (0.6815 to 0.6966) | 0.2480 | 0.5507 (0.5196 to 0.5825) | — |
| Younger fighter | 0.6770 (0.6719 to 0.6822) | 0.2419 | 0.6043 (0.5779 to 0.6298) | — |
| More UFC bouts | 0.7082 (0.7028 to 0.7133) | 0.2575 | 0.4479 (0.4221 to 0.4746) | — |
| `model/elo` | 0.6724 (0.6621 to 0.6826) | 0.2398 (0.2348 to 0.2447) | 0.5721 (0.5455 to 0.5974) | 1.02 (0.67 to 1.32) |
| `model/glicko` | 0.6759 (0.6636 to 0.6883) | 0.2414 (0.2356 to 0.2473) | 0.5780 (0.5486 to 0.6050) | 0.76 (0.49 to 1.03) |
| `model/gbm` | 0.6287 (0.6122 to 0.6461) | 0.2190 (0.2113 to 0.2272) | 0.6564 (0.6277 to 0.6846) | 1.20 (0.98 to 1.43) |
| `model/stack` | 0.6247 (0.6070 to 0.6431) | 0.2172 (0.2091 to 0.2258) | 0.6603 (0.6337 to 0.6860) | 1.15 (0.94 to 1.38) |
| **`model/logistic-v1`** | **0.6257 (0.6085 to 0.6434)** | **0.2177 (0.2098 to 0.2261)** | **0.6525 (0.6236 to 0.6801)** | **1.19 (0.96 to 1.42)** |

The 603 blind bouts with a market price (row minus market for the Δ columns):

| Forecaster | Log loss | Accuracy | Δ log loss vs market | Δ accuracy vs market |
|---|---|---|---|---|
| Coin flip | 0.6931 | 0.5000 | +0.1205 (+0.0887 to +0.1518) | −0.1957 |
| Always fighter A | 0.6885 | 0.5556 | +0.1158 (+0.0826 to +0.1469) | −0.1401 |
| `model/elo` | 0.6660 (0.6527 to 0.6788) | 0.5821 | +0.0933 (+0.0644 to +0.1223) | −0.1136 (−0.1544 to −0.0739) |
| `model/gbm` | 0.6076 (0.5884 to 0.6280) | 0.6882 | +0.0349 (+0.0116 to +0.0580) | −0.0075 (−0.0427 to +0.0281) |
| `model/stack` | 0.6038 (0.5835 to 0.6259) | 0.6816 | +0.0311 (+0.0085 to +0.0543) | −0.0141 (−0.0515 to +0.0265) |
| **`model/logistic-v1`** | **0.6063 (0.5863 to 0.6276)** | **0.6716 (0.6325 to 0.7090)** | **+0.0336 (+0.0110 to +0.0578)** | −0.0240 (−0.0570 to +0.0125) |
| `market/close` | 0.5727 (0.5413 to 0.6044) | 0.6957 (0.6572 to 0.7353) | — | — |
| Market, slope refitted | 0.5721 | 0.6957 | −0.0006 (−0.0018 to +0.0007) | 0 |
| Market + model blend | 0.5654 (0.5334 to 0.5983) | 0.7048 | **−0.0072 (−0.0119 to −0.0024)**; −0.0066 (−0.0112 to −0.0018) vs refitted market | +0.0091 (−0.0057 to +0.0238) |

Production model against the other models, all 1,026 bouts (production
minus row): Elo −0.0467 (−0.0610 to −0.0327); Glicko −0.0502 (−0.0658 to
−0.0352); GBM −0.0030 (−0.0086 to +0.0027); with calibration slope +0.0005
(−0.0004 to +0.0014); stack +0.0010 (−0.0006 to +0.0027).

Segments, production model minus market (priced blind bouts; small samples,
wide intervals):

| Segment | n | Model log loss | Market log loss | Δ log loss (95% CI) |
|---|---|---|---|---|
| 2025 | 490 | 0.6073 | 0.5852 | +0.0221 (−0.0040 to +0.0472) |
| 2026 (to 28 March) | 113 | 0.6021 | 0.5182 | +0.0838 (+0.0307 to +0.1397) |
| One fighter debuting | 94 | 0.6476 | 0.5902 | +0.0574 (−0.0343 to +0.1451) |
| Both with 1+ bouts, one under 5 | 263 | 0.6099 | 0.5670 | +0.0429 (+0.0006 to +0.0849) |
| Both with 5+ UFC bouts | 234 | 0.5859 | 0.5787 | +0.0072 (−0.0177 to +0.0309) |
| Market favourite 80%+ | 115 | 0.4444 | 0.2954 | +0.1490 (+0.0634 to +0.2179) |
| Market favourite 70–80% | 145 | 0.6010 | 0.5610 | +0.0400 (−0.0188 to +0.0972) |
| Market favourite under 70% | 343 | — | — | four buckets, each between −0.019 and +0.002, all spanning zero |
| Scheduled for five rounds | 59 | 0.6475 | 0.6670 | −0.0195 (−0.0803 to +0.0440) |
| Women | 87 | 0.5609 | 0.4880 | +0.0729 (+0.0102 to +0.1351) |
| Men | 516 | 0.6140 | 0.5869 | +0.0270 (+0.0008 to +0.0548) |
| Model and market pick different fighters | 125 | 0.6843 | 0.7000 | −0.0157 (−0.1026 to +0.0691); model right 45.6%, market 55.6% |

Calibration of the production model on the 1,026 blind bouts:

| Forecast | n | Mean forecast | Favourite won |
|---|---|---|---|
| 50–55% | 241 | 0.524 | 0.477 |
| 55–60% | 204 | 0.574 | 0.632 |
| 60–65% | 196 | 0.624 | 0.699 |
| 65–70% | 173 | 0.672 | 0.717 |
| 70–75% | 102 | 0.724 | 0.696 |
| 75–80% | 63 | 0.775 | 0.825 |
| 80%+ | 47 | 0.829 | 0.851 |

**Findings.**

1. **The gap to the market held: +0.0336 (+0.0110 to +0.0578) blind against
   +0.0375 (+0.0294 to +0.0454) in development.** The model does not beat
   the closing line on unseen bouts either. The accuracy gap was 2.4 points
   (67.2% against 69.6%), with an interval that includes zero (−5.7 to
   +1.3); with 603 bouts the test cannot tell 2.4 from the 3.5 seen in
   development.
2. **The advantage over Elo held and was larger:** −0.0467 (−0.0610 to
   −0.0327) on all 1,026 bouts against −0.0267 in development, and +8.0
   points of accuracy (65.3% against 57.2%).
3. **The model's absolute scores are better than in development — and that
   is the period, not the model.** Its blind log loss on priced bouts
   (0.6063) is below the market's long-run 0.6098, which is exactly the kind
   of number that should be distrusted. It is not leakage: on the same bouts
   the market scored 0.5727 (its favourites won 69.6%, against 66.1% in
   development), "pick the younger fighter" alone scored 60.4% (56.9% in
   development), and the model's own log loss had already fallen to 0.635
   and 0.623 in 2023 and 2024. UFC results have been more predictable
   lately, for every forecaster. We also re-ran two probes on the real data
   (experiment `leakage --blind`): deleting every bout from 2025-01-01,
   2025-07-01, 2026-01-01 or 2026-06-01 on leaves all earlier features and
   forecasts bit-identical, and scrambling every result and statistic from
   2025-01-01 (or 2025-07-01) on leaves every earlier forecast, and the
   forecasts for the first affected day, bit-identical while moving 1,008 of
   the 1,039 (747 of the 775) later ones.
4. **Calibration was worse on the blind window: the model was
   under-confident.** Slope 1.19 (0.96 to 1.42) on all bouts and 1.48 (1.18
   to 1.82) on the priced subset; expected calibration error 0.051 (0.033 to
   0.083) against 0.0135 in development. Favourites it rated 60–65% won
   69.9%. The market shows a milder version of the same thing on the same
   bouts (slope 1.10, 0.90 to 1.32), so part of this is the period — but the
   honest reading is that the development-window calibration (slope 1.005)
   overstates how well calibrated the model will be in any one two-year
   stretch. The walk-forward calibration slope step did not fix it (+cal is
   0.0005 better, interval spanning zero), because it is fitted on a past in
   which the model was well calibrated.
5. **None of the model-selection decisions is contradicted, and none is
   confirmed with significance.** GBM is 0.0030 worse than the logistic
   model (exactly the development difference; interval −0.0027 to +0.0086
   for GBM minus logistic). The stack is 0.0010 better (−0.0027 to +0.0006)
   and the calibrated version 0.0005 better (−0.0014 to +0.0004), both
   inside the noise.
6. **The model's information beyond the market replicated, and was larger:**
   the blend improved on the market by 0.0072 (0.0024 to 0.0119), and on the
   slope-refitted market by 0.0066 (0.0018 to 0.0112), using weights fitted
   only on earlier bouts (0.92 / 0.31 for 2025, 0.90 / 0.34 for 2026). Two
   independent windows now show the same sign with intervals excluding zero.
   The size is still small (0.002 to 0.007 of log loss) and the prices are
   not verified closing lines (E-002), so this is evidence that the model is
   not redundant, not evidence of a betting edge.
7. The pattern of weaknesses repeated where the sample allows a reading: the
   gap is on the market's heavy favourites (+0.149 at 80%+) and is not
   distinguishable from zero between experienced fighters (+0.007, −0.018 to
   +0.031) or on bouts the market prices under 70%. The 2026 slice (113
   bouts, one quarter) was the model's worst against the market (+0.084)
   because the market had an exceptional quarter (0.518), not because the
   model deteriorated (0.602).

**Decision.** The production model stands as specified before the test.
Published numbers for the site: on 1,026 unseen bouts, log loss 0.6257
(0.6085 to 0.6434), accuracy 65.3% (62.4% to 68.0%); 0.0336 (0.0110 to
0.0578) behind the closing line where one exists. The blind window is now
spent: it must not be used to tune anything, and the next blind period
starts after 2026-11-21.

## E-009 — Does rating uncertainty explain forecast error? (2026-12-06)

**Question.** Glicko gives every fighter a rating deviation (RD). Are the
model's forecasts worse where RD is high, and should its confidence depend
on RD?

**Setup.** Development window, experiment `uncertainty`. Bouts are grouped
by the larger of the two fighters' RD. In this system RD starts at 200 and,
because UFC fighters compete two or three times a year, never falls far: the
range over scored bouts is 137 to 200, median 183.

| Larger RD of the two | n | Model log loss | Accuracy | Calib. slope | Market log loss (priced n) | Model − market (95% CI) |
|---|---|---|---|---|---|---|
| Under 155 | 295 | 0.6502 | 0.6136 | 0.93 | 0.6143 (288) | +0.0372 (+0.0031 to +0.0673) |
| 155–165 | 798 | 0.6397 | 0.6341 | 1.16 | 0.5936 (763) | +0.0445 (+0.0264 to +0.0626) |
| 165–175 | 1,107 | 0.6393 | 0.6405 | 1.12 | 0.6270 (1,051) | +0.0139 (−0.0040 to +0.0317) |
| 175–185 | 1,134 | 0.6576 | 0.6102 | 0.85 | 0.6237 (1,081) | +0.0347 (+0.0181 to +0.0523) |
| 185–199 | 1,173 | 0.6403 | 0.6402 | 1.20 | 0.6330 (1,128) | +0.0060 (−0.0126 to +0.0250) |
| 200 (a debutant) | 1,528 | 0.6551 | 0.6119 | 0.83 | 0.5766 (1,459) | +0.0771 (+0.0595 to +0.0934) |

Letting the model's confidence depend on RD — a second-level model
z′ = z·(a + b·RD), fitted each year on earlier out-of-sample forecasts:

| Second-level model | Log loss | Δ vs production (95% CI) |
|---|---|---|
| Slope only | 0.6478 | +0.0003 (−0.0001 to +0.0007) |
| Slope + slope × mean RD | 0.6480 | +0.0004 (−0.0001 to +0.0009) |
| Slope + slope × larger RD | 0.6481 | +0.0006 (−0.0003 to +0.0014) |

**Findings.**

1. **No.** The model's own error does not rise with RD: its log loss is
   0.650 in the most-certain bucket and 0.655 in the least, with no order in
   between, and the calibration slope wanders around 1 without a trend.
   Making confidence a function of RD makes the forecast slightly worse.
2. The model already has RD as an input (the *difference* in RD, weight
   −0.11 per typical difference) and the debut flag; there is nothing left
   in the level of RD.
3. What does change with uncertainty is the *market's* advantage: against
   debutants the market is 0.077 better, because it knows what a fighter did
   before the UFC. That is a missing-data problem, not a calibration
   problem, and no function of RD can fix it.

**Decision.** RD is displayed as a measure of how much UFC evidence stands
behind a rating; it is not used to widen or narrow forecasts. The useful
next step for debutants is pre-UFC records, which need a data source we do
not have yet.

## E-010 — Method of victory and "goes the distance" (2026-12-06)

**Question.** Given who wins, can we say how — knockout, submission or
decision — better than division base rates?

**Setup.** `agentpredict.modeling.method`: a three-class ridge multinomial
logistic regression for P(method | winner, loser), fitted on past bouts
described from the winner's side (10 winner inputs, 9 loser inputs — finish
records, recent knockdown, submission, takedown, striking and control rates,
experience, age — plus division weight limit, gender and five-round flag).
It is combined with the production win model by total probability, e.g.
P(goes the distance) = P(A)·P(DEC | A beats B) + P(B)·P(DEC | B beats A).
Describing bouts as (winner, loser) makes the result independent of listing
order. Doctor stoppages count as TKOs; disqualifications and overturned
results are not scored (17 of 6,035). Walk-forward as for the win model;
experiment `method`. There is no market comparison: we hold no historical
method prices.

Development window, 6,018 bouts (KO/TKO 1,932, SUB 1,097, DEC 2,989):

| Forecaster | Goes the distance: log loss | accuracy | Method (3 classes): log loss | Winner and method (6 outcomes): log loss |
|---|---|---|---|---|
| Coin flip × base rates of the last 8 years | 0.6949 (0.6928 to 0.6972) | 0.503 | 1.0248 (1.0162 to 1.0335) | 1.7180 (1.7093 to 1.7266) |
| Win model × base rates | 0.6949 | 0.503 | 1.0248 | 1.6718 (1.6607 to 1.6831) |
| Win model × division, gender and rounds only | 0.6818 (0.6774 to 0.6858) | 0.558 (0.545 to 0.570) | 1.0045 (0.9939 to 1.0143) | 1.6514 (1.6380 to 1.6637) |
| **Win model × method model** | **0.6701 (0.6637 to 0.6757)** | **0.581 (0.570 to 0.594)** | **0.9794 (0.9657 to 0.9925)** | **1.6069 (1.5908 to 1.6211)** |
| Δ method model vs division/rounds only | −0.0117 (−0.0167 to −0.0073) | | −0.0251 (−0.0320 to −0.0185) | −0.0445 (−0.0528 to −0.0365) |

Blind window, 1,025 bouts (KO/TKO 374, SUB 178, DEC 473), scored once with
E-008:

| Forecaster | Goes the distance: log loss | accuracy | Method (3 classes): log loss | Winner and method (6 outcomes): log loss |
|---|---|---|---|---|
| Coin flip × base rates | 0.6937 (0.6932 to 0.6942) | 0.461 | 1.0337 (1.0066 to 1.0595) | 1.7269 (1.6998 to 1.7526) |
| Win model × base rates | 0.6937 | 0.461 | 1.0337 | 1.6593 (1.6239 to 1.6921) |
| Win model × division, gender and rounds only | 0.6841 (0.6756 to 0.6941) | 0.577 (0.547 to 0.606) | 1.0152 (0.9868 to 1.0406) | 1.6408 (1.6048 to 1.6747) |
| **Win model × method model** | **0.6651 (0.6504 to 0.6805)** | **0.621 (0.590 to 0.653)** | **0.9696 (0.9393 to 0.9991)** | **1.5655 (1.5254 to 1.6036)** |
| Δ method model vs division/rounds only | −0.0190 (−0.0291 to −0.0092) | | −0.0457 (−0.0586 to −0.0326) | −0.0753 (−0.0916 to −0.0593) |

Calibration of the method model:

| | Development: mean forecast | observed | Blind: mean forecast | observed |
|---|---|---|---|---|
| KO/TKO | 0.324 | 0.321 | 0.327 | 0.365 |
| Submission | 0.160 | 0.182 | 0.162 | 0.174 |
| Decision | 0.516 | 0.497 | 0.512 | 0.462 |

Variants tried on the development window (Δ against the frozen model, on
distance / method / winner-and-method log loss): trained on all history
instead of the last 8 years +0.0031 / +0.0029 / +0.0024 (the first two
intervals exclude zero); weaker penalty (C = 0.1) +0.0011 / +0.0021 /
+0.0029; stronger penalty (C = 0.003) −0.0007 / −0.0014 / −0.0012, a hair
better, which we did not chase; last 6 or 12 years within ±0.0013; winner's
inputs only +0.0040 /
+0.0048 / +0.0097; loser's inputs only +0.0053 / +0.0149 / +0.0295; finish
records only +0.0001 / +0.0032 / +0.0083; in-fight rates only +0.0043 /
+0.0068 / +0.0108; without age or without experience within ±0.0006.

**Findings.**

1. **The method model beats division base rates clearly, in both windows.**
   For "goes the distance" it is 0.012 better in development and 0.019
   better blind, with intervals excluding zero, and calls it right 58.1% and
   62.1% of the time against 55.8% and 57.7%.
2. Both sides matter, the winner more: who is winning says more about how
   the fight ends than who is losing, but dropping either costs.
3. **Era drift is the main hazard.** Before 2005, 23% of UFC bouts went to
   the judges; in 2012–2024, 50%. A model fitted on all history blames that
   drift on whatever else rose over the same years and over-forecasts
   decisions by three points. Training on the last eight years (with a
   stronger penalty) cut that to two points and improved every score.
4. **It still over-forecasts decisions**, by 2 points in development and by
   5 points on the blind window, when 2025–26 produced unusually many
   knockouts (36.5% against 32.1%). Bouts it gave a 40–50% chance of going
   the distance did so 35.5% of the time (n = 324) on the blind window. It is
   the same weakness as the win model's in E-008: fitted to the past, and
   the last two years were not like the past.
5. Submissions are under-forecast in both windows (16.0% against 18.2%
   and 16.2% against 17.4%).

**Decision.** The method model is kept in the package and evaluated, but is
**not** wired into `forecast_matchup` yet. Before it is shown on the site it
needs the decision bias addressed (a walk-forward intercept correction is
the obvious first try, to be tested on the next blind period, not this one)
and its probabilities stored in the model artifact.
