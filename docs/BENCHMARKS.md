# Benchmarks

Baselines and measured numbers. Every figure names the set of bouts it was
computed on; details and failures are in `EXPERIMENTS.md`.

## Prediction benchmarks

*Measured 2026-12-06. Source: `EXPERIMENTS.md` E-002, E-007, E-008, E-010.
Reproduce with `ap backtest` (headline rows) or
`uv run python research/modeling/experiments.py report [--blind]` (everything).*

All forecasts are for P(fighter A wins) on bouts that had a winner, made
out-of-sample by a model fitted only on earlier bouts (walk-forward, re-fit
each 1 January). Lower log loss and Brier score are better; a coin flip
scores 0.6931 and 0.2500. Intervals are 95%, bootstrapped over whole events.

- **Development window:** 2012-01-01 to 2024-12-14 — 6,035 bouts, 523 events.
  Every modeling choice was made here.
- **Blind test:** 2025-01-01 to 2026-11-21 — 1,026 bouts, 83 events. Scored
  once, after everything was frozen.
- **Market:** de-vigged (power method) moneylines from the Kaggle "Ultimate
  UFC Dataset"; available for 5,770 development and 603 blind bouts (the
  file ends 2026-03-28).

### Headline: every forecaster on all scored bouts

| Forecaster | Dev. log loss | Dev. accuracy | Blind log loss | Blind accuracy |
|---|---|---|---|---|
| Coin flip | 0.6931 | 50.0% | 0.6931 | 50.0% |
| Always fighter A (red corner) ¹ | 0.6806 (0.6757 to 0.6850) | 58.1% (56.9 to 59.5) | 0.6891 (0.6815 to 0.6966) | 55.1% (52.0 to 58.3) |
| Younger fighter at 55% | 0.6843 (0.6818 to 0.6867) | 56.9% (55.7 to 58.1) | 0.6770 (0.6719 to 0.6822) | 60.4% (57.8 to 63.0) |
| More UFC bouts at 55% | 0.6970 (0.6945 to 0.6995) | 50.3% (49.0 to 51.5) | 0.7082 (0.7028 to 0.7133) | 44.8% (42.2 to 47.5) |
| `model/elo` (tuned Elo, results only) | 0.6742 (0.6699 to 0.6787) | 58.1% (56.9 to 59.4) | 0.6724 (0.6621 to 0.6826) | 57.2% (54.6 to 59.7) |
| `model/glicko` | 0.6746 (0.6695 to 0.6797) | 57.9% (56.6 to 59.0) | 0.6759 (0.6636 to 0.6883) | 57.8% (54.9 to 60.5) |
| `model/gbm` (gradient-boosted trees) | 0.6505 (0.6433 to 0.6583) | 61.8% (60.4 to 63.1) | 0.6287 (0.6122 to 0.6461) | 65.6% (62.8 to 68.5) |
| `model/stack` (logistic + trees) | 0.6473 (0.6407 to 0.6539) | 62.6% (61.4 to 63.8) | 0.6247 (0.6070 to 0.6431) | 66.0% (63.4 to 68.6) |
| **`model/logistic-v1` (production)** | **0.6475 (0.6409 to 0.6543)** | **62.5% (61.2 to 63.7)** | **0.6257 (0.6085 to 0.6434)** | **65.3% (62.4 to 68.0)** |

¹ Not a model: listing order is the promoter's opinion. Reported because it
is a strong naive baseline that no model is allowed to use.

### Against the closing market, on the bouts that have a price

| Forecaster | Dev. log loss (5,770 bouts) | Dev. Δ vs market | Blind log loss (603 bouts) | Blind Δ vs market |
|---|---|---|---|---|
| `market/close` | 0.6098 (0.5999 to 0.6193) | — | 0.5727 (0.5413 to 0.6044) | — |
| `model/elo` | 0.6745 | +0.0647 (+0.0563 to +0.0732) | 0.6660 | +0.0933 (+0.0644 to +0.1223) |
| **`model/logistic-v1`** | **0.6472** | **+0.0375 (+0.0294 to +0.0454)** | **0.6063** | **+0.0336 (+0.0110 to +0.0578)** |
| Market + model blend ² | 0.6077 | −0.0020 (−0.0039 to −0.0002) | 0.5654 | −0.0072 (−0.0119 to −0.0024) |

| | Development | Blind |
|---|---|---|
| Market accuracy | 66.1% (64.9 to 67.3) | 69.6% (65.7 to 73.5) |
| Production model accuracy, same bouts | 62.6% (61.4 to 63.9) | 67.2% (63.3 to 70.9) |
| Accuracy difference | −3.5 points (−4.8 to −2.1) | −2.4 points (−5.7 to +1.3) |
| Production model minus Elo, all bouts, log loss | −0.0267 (−0.0324 to −0.0211) | −0.0467 (−0.0610 to −0.0327) |

² Two weights on the market's and the model's log-odds, fitted each year on
earlier bouts only. Against the market with its own slope refitted the same
way, the blend is −0.0021 (−0.0039 to −0.0003) in development and −0.0066
(−0.0112 to −0.0018) blind.

**What these numbers say.**

- The production model is clearly better than any rating system and any
  naive rule, and clearly worse than the closing line: about 0.034–0.038 of
  log loss and 2–4 points of accuracy behind, in both windows.
- It is not redundant with the market: a blend is slightly but measurably
  better than the market alone in both windows.
- Blind-window scores are *lower* than development scores for every
  forecaster including the market. That is not evidence that the model
  improved. Only paired comparisons on the same bouts mean anything across
  periods.
- **The blind window is uneven, and the market comparison covers only its
  first 15 months.** The odds file ends 2026-03-28. On the 628 blind bouts
  up to that date the model scores 0.6110 / 66.6%; on the 398 after it,
  0.6489 / 62.9%, which is development level. By half-year the model's log
  loss runs 0.608, 0.618, 0.628, 0.649. So "an easier period" describes
  2025, not the back third of the window, and nothing is known about the
  model-to-market gap after March 2026 until the live ledger measures it.

### Independent audit of the backtest

A second reviewer, working from the code and a copy of the database without
the author's notes, checked the pipeline for leakage:

- The headline blind numbers reproduce from `backtest_forecasts` and fight
  results alone, and the model-to-market gap is on identical bouts.
- For 20 random bouts (8 blind), all 29 features for both fighters were
  recomputed by hand from rows dated before the bout: they match the
  pipeline to 15 significant figures.
- Fighter order carries no signal into the model: fighter A won every
  decisive bout in the 1994–2009 data and 54–63% a year since, but randomly
  swapping A and B in the raw bouts and rebuilding changes forecasts by less
  than 1e-15.
- Every stored forecast has `trained_through` before its event date, and
  re-running the walk-forward reproduces the stored rows exactly.
- All 6,922 odds rows join on the same date and the right orientation.

Caveats it raised, besides the uneven window above:

- Development numbers are tuned in-sample (features, ridge strength, rating
  constants, half-life); the variants tried differ by 0.003 or less, so the
  optimism is probably of that order. Blind numbers are not affected.
- E-001 swept Elo settings on bouts through 2026, before the blind window
  was defined. Using untuned Elo instead moves the production model's blind
  log loss from 0.6257 to 0.6249; the Elo baseline row itself would be
  0.6840 instead of 0.6724.
- 57 bouts later overturned to no contests (none in the blind window) are
  treated as no contests from fight night, which uses hindsight.
- `model/gbm` and `model/stack` may be reading whether a fighter's reach is
  missing *today*, which is related to outcomes in old data. The production
  logistic model cannot see missingness. Not ablated.
- Not checked: the raw data against official sources, and whether the
  Kaggle prices are true closing lines.

### Calibration of the production model

| | Development | Blind |
|---|---|---|
| Calibration slope (1 = ideal; above 1 = under-confident) | 1.005 (0.909 to 1.097) | 1.19 (0.96 to 1.42) |
| Expected calibration error | 0.0135 (0.0094 to 0.0287) | 0.051 (0.033 to 0.083) |
| Brier score | 0.2281 (0.2250 to 0.2313) | 0.2177 (0.2098 to 0.2261) |
| Largest forecast issued | 91.7% | 88.7% |

Well calibrated over thirteen years; under-confident over the two blind
years, when favourites won unusually often (the market's favourite won 69.6%
of priced blind bouts against 66.1% in development).

### Where the model is weakest against the market (development window)

| Segment | n | Δ log loss vs market |
|---|---|---|
| Both fighters debuting | 265 | +0.1001 (+0.0623 to +0.1379) |
| One fighter debuting | 997 | +0.0797 (+0.0566 to +0.1003) |
| Market favourite 80%+ | 660 | +0.1102 (+0.0784 to +0.1403) |
| Market favourite 70–80% | 1,311 | +0.0628 (+0.0445 to +0.0805) |
| Both with 5+ UFC bouts | 1,809 | +0.0221 (+0.0094 to +0.0342) |
| Title fights | 229 | +0.0058 (−0.0311 to +0.0419) |

When model and market pick different fighters (1,578 bouts, 27%), the market
is right 56.4% of the time and the model 43.9%.

### Method of victory (no market comparison available)

| Forecaster | Dev. "goes the distance" log loss (6,018 bouts) | Dev. accuracy | Blind log loss (1,025 bouts) | Blind accuracy |
|---|---|---|---|---|
| Base rates of the last 8 years | 0.6949 (0.6928 to 0.6972) | 50.3% | 0.6937 (0.6932 to 0.6942) | 46.1% |
| Division, gender and rounds only | 0.6818 (0.6774 to 0.6858) | 55.8% | 0.6841 (0.6756 to 0.6941) | 57.7% |
| Method model | 0.6701 (0.6637 to 0.6757) | 58.1% | 0.6651 (0.6504 to 0.6805) | 62.1% |
| Method model minus division/rounds | −0.0117 (−0.0167 to −0.0073) | | −0.0190 (−0.0291 to −0.0092) | |

Known bias: it forecast decisions in 51.2% of blind bouts; 46.2% went to a
decision. Not yet exposed through `forecast_matchup`.

### Data behind the benchmarks

| | |
|---|---|
| Completed bouts in the database | 9,027 (1994-03-11 to 2026-12-05); 37 have no round statistics |
| Odds rows joined | 6,922 of 6,924 priced rows (99.97%); 6,897 usable after dropping 25 implausible books |
| Derived tables | `fighter_rating_history` 18,054 rows; `fighter_current_rating` 2,791 fighters (810 active); `backtest_forecasts` 47,371 rows |
| Full rebuild (`ap load-odds`, `ap rate`, `ap backtest`, `ap train`) | under a minute on the project server (7 + 1 + 40 + 3 seconds) |
