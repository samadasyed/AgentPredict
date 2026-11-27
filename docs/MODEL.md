# The prediction model

What the production win-probability model is, what goes into it, how well it
does, where it is weak, and how to rebuild it. Evidence for every claim is in
`EXPERIMENTS.md` (E-002 to E-010); headline numbers are in `BENCHMARKS.md`.

## In one paragraph

`model/logistic-v1` is a ridge-penalised logistic regression on 29
differences between two fighters, each computed only from UFC bouts that
finished before the day of the forecast. It has no intercept, so
P(A beats B) = 1 − P(B beats A) exactly and the order in which the fighters
are listed cannot matter. On 1,026 bouts it had never seen (2025-01-01 to
2026-11-21) it scored a log loss of 0.6257 (0.6085 to 0.6434) and picked the
winner 65.3% of the time; a tuned Elo scored 0.6724 and 57.2%. It does
**not** beat the betting market: where a closing price exists it is 0.034
(0.011 to 0.058) worse in log loss on the blind bouts and 0.038 (0.029 to
0.045) worse over 2012–2024. It was chosen over gradient-boosted trees and a
stacked ensemble because neither was better and it is the one a reader can
check by hand.

## What it forecasts

The probability that fighter A beats fighter B, **given that the bout has a
winner** (draws and no-contests, 1.7% of bouts, are outside it). Nothing
else: not the method, not the round. A separate method-of-victory model
exists and is evaluated (E-010) but is not exposed yet.

## Guarantees, and the tests that hold them

| Guarantee | How it is enforced | Test |
|---|---|---|
| A forecast uses only bouts from strictly earlier days | One chronological pass; a whole day's features are emitted before any of that day's results are applied; the object describing an upcoming bout has no result fields | `tests/test_features.py` (truncating or rewriting history from any day on leaves every earlier feature bit-identical; a spy proves a bout's own statistics are never read before its features are emitted) |
| Two bouts on the same day cannot see each other | Day batching | `tests/test_features.py` |
| P(A, B) = 1 − P(B, A) exactly | Inputs are differences; no intercept; the probability is computed from the favourite's side | `tests/test_features.py`, `tests/test_models.py`, `tests/test_production.py` |
| Listing order (the corner) is never an input | No feature is derived from it; antisymmetry makes it unlearnable | corner-swap tests in `tests/test_features.py` |
| Second-level models see only past out-of-sample forecasts | `walk_forward` fits blends on earlier folds' forecasts | `tests/test_backtest.py` |
| A stored backtest forecast was made by a model fitted before the bout | `trained_through` < event date for every row | `tests/test_production.py` |
| Same data and cut-off give a byte-identical model file | Deterministic Newton fit, sorted JSON | `tests/test_production.py` |

The same two probes were also run on the real database across the blind
window (`experiments.py leakage --blind`): deleting or scrambling every bout
from a date on changes no earlier forecast by a single bit.

## Inputs

For each fighter the feature pass keeps running totals and ratings. On the
day of a bout it produces, for each fighter, the quantities below; the model
sees fighter A's value minus fighter B's. If either fighter's date of birth,
reach or height is unknown, that difference is zero.

| Family | Input (per fighter) | Definition |
|---|---|---|
| Ratings | `glicko` | Glicko rating: starts at 1500 with deviation 200; decisions count as fractional wins (unanimous 0.91, majority 0.61, split 0.55) |
| | `glicko_rd` | Its rating deviation on the day, widened for time since the last bout |
| | `elo` | Elo, K = 56, doubled for a newcomer and decaying toward 56 with each bout (factor 1 + e^(−bouts/4)), same fractional decisions, pulled 20% a year toward 1500 while idle |
| | `perf` | Performance rating: an Elo (K = 80) whose "result" is 30% who won and 70% the bout's performance score — how likely a fighter with that edge in strikes, knockdowns, control, takedowns and submission attempts was to have won |
| UFC experience | `log_bouts`, `log_minutes` | log(1 + UFC bouts), log(1 + UFC cage minutes) |
| | `debut` | 1 if no earlier UFC bout |
| | `log_five_round_bouts`, `log_title_bouts` | log(1 + count) |
| | `years_in_ufc` | Years since the first UFC bout |
| Age | `age`, `age_sq`, `age_over_34` | Age in years; (age − 30)² / 10; years past 34 |
| Reach and height | `reach`, `height` | Inches |
| Striking | `w_slpm`, `w_sapm` | Significant strikes landed / absorbed per minute |
| | `w_sig_acc`, `w_sig_acc_against` | Share of own / of opponents' significant strikes that landed |
| | `w_kd_p15`, `w_kd_abs_p15` | Knockdowns scored / suffered per 15 minutes |
| Grappling | `w_td_p15`, `w_td_abs_p15` | Takedowns landed / conceded per 15 minutes |
| | `w_td_acc`, `w_td_acc_against` | Share of own / of opponents' takedown attempts that succeeded |
| | `w_sub_p15`, `w_sub_abs_p15` | Submission attempts made / faced per 15 minutes |
| | `w_ctrl_share`, `w_ctrl_abs_share` | Share of cage time spent in control / being controlled |

All `w_` rates are recency-weighted (a bout two years old counts half) and
shrunk toward the running average of the bout's division with the weight of
three typical bouts, so a fighter with one 40-second knockout does not get an
absurd rate. A debutant's rates are exactly the division average. Rates come
from our own per-round statistics; the "career averages" printed on fighter
profile pages are as of today and are never used.

Built by the feature pass, tested, and **left out** because they did not
improve the walk-forward score (E-004): win and finish records, streaks and
form, layoff length, stance, weight-class moves, strength of schedule,
career-long and opponent-adjusted versions of the rates, style mix, four
interaction terms, and card position.

### How much each input moves a forecast

The model fitted on every bout through 2026-12-05 (8,870 bouts with a
winner). "Per typical difference" is the change in log-odds for a difference
of one root-mean-square between two fighters; "mean contribution" is the
average absolute effect over bouts since 2012.

| Input (difference) | Typical difference | Log-odds per typical difference | Mean absolute contribution |
|---|---|---|---|
| `age` | 5.2 years | −0.278 | 0.222 |
| `perf` | 84 points | +0.255 | 0.193 |
| `glicko` | 101 points | +0.165 | 0.125 |
| `w_td_p15` | 0.87 | +0.169 | 0.117 |
| `log_bouts` | 0.98 | −0.142 | 0.111 |
| `w_ctrl_abs_share` | 0.082 | −0.141 | 0.104 |
| `w_sapm` | 0.73 | −0.125 | 0.099 |
| `glicko_rd` | 20 points | −0.112 | 0.087 |
| `w_sig_acc` | 0.051 | +0.116 | 0.083 |
| `log_minutes` | 1.85 | +0.108 | 0.078 |
| `w_td_abs_p15` | 0.70 | +0.097 | 0.070 |
| `w_ctrl_share` | 0.095 | −0.093 | 0.066 |
| `years_in_ufc` | 3.7 years | −0.087 | 0.065 |
| `w_td_acc` | 0.099 | −0.079 | 0.056 |
| `elo` | 68 points | −0.072 | 0.054 |
| `w_sig_acc_against` | 0.048 | −0.073 | 0.054 |
| `reach` | 3.0 in | +0.068 | 0.053 |
| `w_td_acc_against` | 0.109 | −0.060 | 0.044 |
| `log_five_round_bouts` | 0.61 | +0.082 | 0.040 |
| `debut` | 0.44 | −0.091 | 0.036 |
| `age_sq` | 3.4 | −0.041 | 0.026 |
| `height` | 2.5 in | +0.034 | 0.025 |
| `w_sub_abs_p15` | 0.39 | −0.039 | 0.024 |
| `w_sub_p15` | 0.48 | +0.025 | 0.015 |
| `w_kd_abs_p15` | 0.21 | −0.017 | 0.012 |
| `age_over_34` | 1.8 years | −0.015 | 0.007 |
| `w_kd_p15` | 0.29 | −0.011 | 0.007 |
| `log_title_bouts` | 0.51 | +0.018 | 0.007 |
| `w_slpm` | 0.79 | −0.001 | 0.001 |

By family (mean absolute contribution of the family's total): Ratings 0.288,
Age 0.241, Striking 0.162, Grappling 0.123, UFC experience 0.110, Reach and
height 0.073. The typical forecast makes its favourite about 62%; only 41 of
the 6,035 development forecasts exceeded 85%.

**Read the families, not the single inputs.** Inputs inside a family are
strongly correlated, and ridge regression splits a shared signal between
them in ways that are not individually meaningful: Elo has a *negative*
weight next to Glicko and the performance rating, and conceding takedowns a
positive one next to control time. The family totals are stable and
sensible; `forecast_matchup` reports factors by family for this reason and
lists the single inputs only as supporting detail.

## Using it

```python
from datetime import date
from agentpredict import db
from agentpredict.config import load_settings
from agentpredict.modeling.production import forecast_matchup

conn = db.connect(load_settings().db_path, read_only=True)
f = forecast_matchup(conn, fighter_a_id, fighter_b_id, date(2026, 12, 12),
                     scheduled_rounds=5, is_title_fight=False, weight_class="Lightweight")
f.prob_a, f.prob_b          # sum to exactly 1
f.factors                   # six families, largest effect first; log_odds sum to f.log_odds_a
f.fighter_a, f.fighter_b    # as-of facts, every rate with its sample size
f.notes                     # plain-language caveats (debutant, unknown age, retrospective)
f.as_dict()                 # JSON-ready
```

Signature (module `agentpredict.modeling.production`):

```python
def forecast_matchup(conn, fighter_a_id: int, fighter_b_id: int, on: date, *,
                     scheduled_rounds: int = 3, is_title_fight: bool = False,
                     weight_class: str | None = None,
                     artifact: Artifact | None = None) -> MatchupForecast
```

- Only completed bouts dated **before** `on` inform the forecast; scheduled
  bouts are ignored. Calling it for a past date reproduces what would have
  been forecast that morning (with today's model unless an older artifact is
  passed; a note says so).
- `artifact` defaults to the newest file under `<data_dir>/models/`. It
  raises `FileNotFoundError` if there is none (run `ap train`),
  `LookupError` for an unknown fighter id, `ValueError` if both ids are the
  same, and `RuntimeError` if the artifact was trained with different feature
  settings from the code's.
- `weight_class` defaults to the division both fighters last fought in, and
  only sets which division average small samples are shrunk toward.
  **`scheduled_rounds` and `is_title_fight` are accepted and echoed but do
  not change the production forecast**: no input that uses them earned its
  place. They are in the signature so a later model can use them without a
  change for callers.
- A fighter with no completed UFC bout (including one that exists only as a
  name, with no age, reach or stance) is handled: two such fighters get
  exactly 50%; one against a veteran gets a forecast driven by the veteran's
  ratings and the debut flag, with a note saying how little it rests on.
- Each factor is `Factor(name, log_odds, favours, inputs)`; positive
  `log_odds` favours fighter A. Each input lists both fighters' values as
  the model used them (shrunk, as of the date) and its own signed log-odds.
- Fighter facts (`FeatureBuilder.profile`) are *unshrunk* — what actually
  happened — each rate as `{"value", "sample"}` with the minutes or attempts
  behind it, plus record, cage minutes, last fight, age, and the three
  ratings.
- It never writes anything. Publishing a forecast to the ledger is the
  caller's decision.
- The fighter state for a date is cached in-process (one date at a time)
  and rebuilt when the completed bouts change. Measured: 98 forecasts across
  six dates in about 7 s, so group calls by date.

## Derived tables

| Table | Written by | Contents |
|---|---|---|
| `historical_moneylines` | `ap load-odds <csv>` | Raw American prices per fight, oriented to our fighter A/B, with the join rule used |
| `fighter_rating_history` | `ap rate` | Per fighter per completed bout: Glicko rating and RD before and after |
| `fighter_current_rating` | `ap rate` | Per fighter: rating, RD as of the build date, bouts, last fight date, division of the last bout, `is_active` (fought within 730 days) |
| `backtest_forecasts` | `ap backtest` | Out-of-sample P(A) per fight for `model/elo`, `model/glicko`, `model/logistic-v1`, `model/gbm`, `model/stack`, with `trained_through`; plus `market/close` where a price exists (`trained_through` NULL) |

The display rating is the Glicko-style system (E-003): it forecasts as well
as Elo and its RD says how much evidence a rating rests on. RD starts at 200
and in practice stays between about 135 and 200, because UFC fighters
compete only two or three times a year; a rating is never very certain.
`backtest_forecasts` has rows from 2008 on (the first walk-forward year;
`model/stack` from 2010); bouts before that have no out-of-sample forecast.

## Rebuilding everything

From a database that has the core tables (events, fights, fighters,
fight_round_stats) populated:

```bash
uv sync --extra model
uv run ap migrate                      # creates the four derived tables (migrations 0010-0012)
uv run ap load-odds data/external/kaggle_mdabbert_ultimate_ufc/ufc-master.csv
uv run ap rate                         # fighter_rating_history, fighter_current_rating
uv run ap backtest                     # backtest_forecasts; prints the headline table
uv run ap train                        # <data_dir>/models/logistic-v1_<last bout date>.json
```

About 35 seconds in total. Every command is idempotent and replaces its own
output. `ap train --cutoff YYYY-MM-DD` fits on bouts before a date (the file
is named for the last bout used). `ap rate --as-of YYYY-MM-DD` computes the
tables as they would have stood on a date.

**When to re-run.** After every card: `ap rate` (ratings and activity
flags change) and `ap backtest` (cheap, and it extends the out-of-sample
record). `ap train` once a year is enough — re-fitting quarterly or
half-yearly did not improve the score (E-005) — but re-fitting after every
card is harmless, deterministic, and keeps `trained_through` current.
`forecast_matchup` always uses fighter state up to the day before `on`,
whatever the age of the coefficients.

**The model file** is JSON: model name, `trained_through`, the 29 input
names with their scale and coefficient, ridge strength, number of training
bouts, the feature settings it was built with, and two score blocks —
in-sample, and the walk-forward score of the same recipe over the same data
(the honest one). No pickles, no code.

## Known weaknesses

1. **It trails the closing line everywhere, by about 0.035 log loss and 2–4
   points of accuracy.** When it disagrees with the market about who wins,
   the market is right 56% of the time (E-007, E-008).
2. **Debutants.** With no UFC bouts the model knows a fighter's age, reach
   and height and nothing else — not the pre-UFC record, the level of the
   previous promotion, or the camp. The market does: the gap is +0.080 with
   one debutant and +0.100 with two, against +0.022 between experienced
   fighters. One bout in four in the scored set involves a debutant (1,528
   of 6,035).
3. **It cannot identify a heavy favourite.** It rarely goes above 85%. In
   bouts where the market makes someone an 80%+ favourite, the model's own
   favourite averages 68%, and that bucket carries the largest gap (+0.110
   development, +0.149 blind).
4. **Calibration is good on average and can be off for a year or two.**
   Slope 1.005 over 2012–2024, but 1.19 (0.96 to 1.42) on the blind window,
   when favourites won unusually often and the model was under-confident
   (E-008). A recalibration step fitted on the past did not help.
5. **It sees only what is in UFC round statistics.** Injuries, weight-cut
   trouble, short-notice replacements, camp changes, and anything that
   happened outside the UFC are invisible. A fighter returning from a long
   layoff is treated as the fighter they were, with slightly staler rates.
6. **Sparse or missing data.** 37 completed bouts have no round statistics
   (they update records and ratings only); reach is missing for about 27%
   of fighters and date of birth for about 7%, in which case that difference is
   treated as zero. Age is the most valuable single input, so a missing date
   of birth costs real accuracy for that bout.
7. **Single-input explanations are not causal.** See "Read the families"
   above.
8. **Women's bouts and small divisions** rest on fewer bouts (739 priced
   women's bouts in development); the gap to the market there is a little
   larger (+0.046) with a wide interval.
9. **The market benchmark itself is imperfect**: one compiled file of
   "closing-range" prices without timestamps, ending 2026-03-28, covering
   59% of the blind bouts.

## What was tried and did not work

Gradient-boosted trees (0.003 worse, both windows); stacking and averaging
(no gain); a calibration slope (no gain); opponent-adjusted statistics (not
better than plain recent rates); win streaks, form, layoff, stance,
weight-class moves, strength of schedule, finish records; softening training
labels toward the performance score; down-weighting old bouts; re-fitting
more often than yearly; making confidence depend on rating deviation (E-009);
card position. Details and numbers in `EXPERIMENTS.md`.

## Next steps that the evidence points to

1. **Pre-UFC records for debutants** — the largest identified gap, and a
   data problem rather than a modeling one.
2. **Market + model blend** as the headline forecast where a price exists:
   it was better than the market alone in both windows (E-007, E-008).
3. **Method of victory**: fix the decision bias, store the model in the
   artifact, expose it through `forecast_matchup` (E-010).
4. A new blind period starts after 2026-11-21. The 2025–26 window is spent
   and must not be used for tuning.
