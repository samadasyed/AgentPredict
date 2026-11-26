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
