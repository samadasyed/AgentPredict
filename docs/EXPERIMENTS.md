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
