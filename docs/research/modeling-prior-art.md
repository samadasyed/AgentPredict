# UFC fight-outcome modeling: critical review of prior art

Compiled 2026-12-05 for AgentPredictMMA. All URLs were retrieved on that date.

**How to read this document.** Every quantitative claim carries one of these evidence grades:

- **[PR]** peer-reviewed paper or doctoral thesis.
- **[PRAC]** practitioner write-up (GitHub README, analytics site, blog). Self-reported and unreviewed. I only cite those that publish sample sizes and a chronological evaluation.
- **[DERIVED]** my own arithmetic or inference from cited numbers.
- **[JUDGMENT]** my recommendation where evidence is thin.

Two caveats about the evidence base as a whole:

1. The peer-reviewed MMA forecasting literature is tiny. The best current evidence on "model vs market" comes from a handful of 2026 GitHub projects that ran leak-audited walk-forward backtests. They agree with each other closely, which is reassuring, but none is independently replicated.
2. Several analytics sites cited here (CageIQ, CageOracle, AgentMMA) are commercial products, and at least AgentMMA is a direct competitor. I use them only where they publish sample sizes, intervals and method. Their numbers should be re-derived on our own database before we rely on them.

---

## 0. Bottom line

| Quantity | Honest number | Grade |
|---|---|---|
| Closing-line favourite win rate, long run | 66.5–67.0% (n ≈ 6,800–7,100, 2007–2026) | PRAC, consistent with PR |
| Closing-line favourite win rate, 2023–2026 | 69–71% | PRAC |
| Vig-free closing log loss, 2016–2026 | 0.606 (Brier 0.210, AUC 0.73, ECE 0.024; n = 4,636) | PRAC |
| Vig-free closing log loss, 2023–2026 | 0.574–0.583 (Brier ≈ 0.199) | PRAC |
| Opening line | 65.4% accuracy, log loss 0.620 (n = 2,040, 2021–2026) | PRAC |
| Elo alone | 55–57% accuracy, log loss 0.677–0.685 | PRAC |
| Best leak-free stats-only models | 62–65.5% accuracy, log loss 0.630–0.650 | PRAC |
| Gap, stats-only model vs close | 0.035–0.075 log loss worse, 4–9 points of accuracy worse | PRAC |
| Model blended into close | −0.001 to −0.005 log loss vs close, at the edge of significance | PRAC |
| Public model that beats the close on its own | None found | — |

A stats-only model that reports more than about 68% accuracy, or a log loss within 0.01 of the closing line on 1,000+ fights, should be presumed to have a leak until proven otherwise.

---

## 1. Benchmarks: how good is the market, and how good are honest models?

### 1.1 Closing-line accuracy and proper scores

| Source | Fights | Window | Fav. win % | Log loss | Brier | Other | Odds source |
|---|---|---|---|---|---|---|---|
| fightline-ml [PRAC] | 4,636 | 2016-01 → 2026-10 | 66.70 | 0.6063 | 0.2096 | AUC 0.7319, ECE 0.0240 | Kaggle "ultimate UFC" close, cross-checked |
| fightline-ml, dev window [PRAC] | 2,154 | 2010 → 2015 | 65.05 | 0.6133 | 0.2131 | AUC 0.7208 | same |
| CageIQ [PRAC] | 7,106 | 2007-07 → 2026-11 | 67.0 (65.9–68.1) | — | — | implied 66.9% | BestFightOdds closing mid |
| Robbins 2023 [PR] | 6,190 | 2007-06 → 2022-12 | — | — | — | calibration slope 95% CI [0.983, 1.08]; booksum 4.60% | BestFightOdds |
| mma-prediction (dylanmryan) [PRAC] | 3,310 | 2018 → 2025 folds | — | 0.6099 | — | — | — |
| ufc-fight-prediction (Onggo) [PRAC] | 1,950 | 2022 → 2026 | ≈69 | 0.6066 | 0.2024 | — | archived closes |
| ufc-predictor (Sadineni) [PRAC] | 1,200 | 2023-06 → 2026 | 70.2 | 0.582 | 0.199 | ECE 0.033 | no-vig close |
| ufc-market-efficiency [PRAC] | 1,645 | 2023 → 2026 | 70.0 | 0.583 | — | — | de-vigged |
| ufc-betting-model (Bernal) [PRAC] | 1,141 | not stated | 69.5 | 0.582 | 0.199 | ECE 0.030 | no-vig |
| CageIQ Polymarket study [PRAC] | 878 | 2024-04 → 2026-10 | 70.8 | 0.574 | — | Polymarket: 70.6%, 0.576 | BestFightOdds close |
| CageOracle [PRAC] | 2,040 | 2021 → 2026 | 67.8 | 0.599 | — | open: 65.4%, 0.620 | BestFightOdds median |
| Pinnacle audit via AgentMMA [PRAC] | 558 | 2019 → 2021 | 66.31 | — | — | — | Pinnacle close |
| Holmes et al. 2023 [PR] | 327 | 2018, no debutants | 61.16 | — | — | over-round 4.25% | BestFightOdds |

Sources:
[fightline-ml](https://github.com/AnthonyOlakangil/fightline-ml) ·
[CageIQ favourites](https://cageiq.app/research/ufc-favorites-win-rate/) ·
[Robbins 2023, Am. J. Management 23(2)](https://myweb.ecu.edu/robbinst/PDFs/Weak%20Form%20Efficiency%20in%20Sports%20Betting%20Markets.pdf) ·
[mma-prediction](https://github.com/dylanmryan/mma-prediction) ·
[Onggo RESULTS.md](https://github.com/Vincent-Onggo/ufc-fight-prediction/blob/main/moneyline/RESULTS.md) ·
[Sadineni](https://github.com/Advait-Sadineni/ufc-predictor) ·
[ufc-market-efficiency](https://github.com/Vlad4304/ufc-market-efficiency) ·
[Bernal](https://github.com/jaimebernalm/ufc-betting-model) ·
[CageIQ Polymarket](https://cageiq.app/research/ufc-polymarket-accuracy/) ·
[CageOracle open vs close](https://cageoracle.com/research/opening-odds-vs-closing-odds-ufc) ·
[AgentMMA favourites](https://agentmma.com/mma-lab/ufc-favorites-win-rate) ·
[Holmes thesis, ch. 3](https://livrepository.liverpool.ac.uk/3166169/1/201232216_May2022.pdf)

Reading these together:

- **The long-run favourite hit rate is 66.5–67%.** Two independent samples of about 7,000 fights agree.
- **The market's log loss depends heavily on the window.** It is about 0.61 on 2010–2019 fights and about 0.575–0.585 on 2023–2026 fights. CageIQ's yearly table shows why: favourites won 61–65% in 2015, 2016, 2018, 2019 and 2021, against 69–72% in 2023, 2024 and 2026. Part of that is probably more lopsided matchmaking (a perfectly calibrated market scores lower log loss when its prices are more extreme), not a sharper market. [DERIVED] The practical rule: **never compare a model's score to a market score from a different set of fights.**
- **A single year is noisy.** Holmes et al. measured the bookmaker at only 61.2% on 327 fights in 2018; CageIQ's 2018 figure on 426 fights is 64.8% with a 95% range of 60.1–69.2%.
- **Polymarket and sportsbook closes are interchangeable as benchmarks.** Correlation 0.987; log-loss difference +0.0022 (−0.0026 to +0.0064).

### 1.2 Calibration by odds band

CageIQ, 7,106 fights, BestFightOdds closing mid, proportional de-vig [PRAC]:

| Favourite's implied chance | Fights | Won | Implied | Diff (pts) |
|---|---|---|---|---|
| 50–55% | 930 | 52.5% | 52.6% | −0.1 |
| 55–60% | 1,192 | 57.6% | 57.6% | −0.1 |
| 60–65% | 1,206 | 59.5% | 62.5% | −2.9 |
| 65–70% | 1,158 | 68.7% | 67.4% | +1.2 |
| 70–75% | 933 | 71.4% | 72.4% | −1.0 |
| 75–80% | 791 | 79.1% | 77.3% | +1.8 |
| 80–85% | 539 | 85.5% | 82.3% | +3.2 |
| 85–90% | 270 | 89.3% | 87.3% | +2.0 |
| 90–100% | 87 | 92.0% | 91.7% | +0.3 |

No band is individually significant. The pattern above 75% (favourites winning slightly more than priced) is the favourite–longshot signature discussed next.

### 1.3 Favourite–longshot bias (FLB)

The literature looks contradictory, but it reconciles:

| Study | Sample | Finding |
|---|---|---|
| Robbins 2023 [PR] | 6,190 UFC fights, 2007–2022 | Calibration slope CI [0.983, 1.08] contains 1, yet returns differ across 20 odds bins (ANOVA p < 2e-16); "statistically significant longshot bias". Mean return −5.82% vs 4.40% margin. Slight underdogs +2.4% (p ≈ 0.06). |
| Miller & Nichols 2026 [PR] | Tapology data; n not in abstract | No FLB; market "largely efficient"; youth and travel not fully priced; favourites in women's bouts look promising; few significant out-of-sample returns. I could only read the abstract. |
| Miller dissertation (UNR), via AgentMMA [PR, second-hand] | 2,122 numbered-card bouts, 2009–2023 | All favourites −4.68% per unit, all underdogs −9.99%. Reverse bias in title fights: favourites lost about 11%. |
| fightline-ml [PRAC] | 4,636 | Recalibrating the vig-free line with slope 1.02–1.11 improves log loss by 0.0009 (CI −0.0016 to −0.0001, p = 0.018). Favourites priced ≥ 0.85 lost only 8.3% of 72 dev-window bouts. |
| CageOracle [PRAC] | ≈4,500 appearances, 2021–2026 | Flat-bet return: heavy underdogs (<20%) −40%, underdogs −13%, coin flips −6%, favourites −0.5%, heavy favourites (>80%) +2.5%. |
| CageOracle open vs close [PRAC] | 2,040 | Heavy favourites returned +3.9% at the open, +1.9% at the close. |

Sources: Robbins (above) ·
[Miller & Nichols, J. Econ. Finance 50(1)](https://link.springer.com/article/10.1007/s12197-026-09757-x) ([abstract](https://ideas.repec.org/a/spr/jecfin/v50y2026i1d10.1007_s12197-026-09757-x.html)) ·
[CageOracle closing odds](https://cageoracle.com/research/does-vegas-misprice-fighters)

Interpretation:

- There is a **mild FLB in returns**, and a slope slightly above 1 in probability space. It is worth roughly 0.001 log loss. It is too small to bet on after vig, except possibly on heavy favourites early in the week.
- Much of it is a **de-vigging artefact**. Proportional normalisation assumes margin scales with probability; books appear to load margin more evenly in absolute terms, so proportional de-vig overstates longshots. See [Data Golf](https://datagolf.com/fav-longshot-not-a-bias) and Štrumbelj 2014, who found Shin's method beats basic normalisation ([doi](https://doi.org/10.1016/j.ijforecast.2014.02.008)); the power method is the other standard alternative ([R `implied` docs](https://search.r-project.org/CRAN/refmans/implied/html/implied_probabilities.html)).
- **Consequence for us:** the benchmark must be reported under at least two de-vig methods (proportional and Shin or power), plus a "recalibrated market" control. fightline-ml's most useful lesson is that its market-plus-model blend beat the raw vig-free line (p = 0.048) but was indistinguishable from the recalibrated market alone (p = 0.889). The model added nothing; the slope fix did all the work.

### 1.4 Variation by segment

| Segment | Fights | Favourite won | Implied | Diff | Source |
|---|---|---|---|---|---|
| Men | 6,283 | 66.8% | 66.9% | −0.1 | CageIQ [PRAC] |
| Women | 823 | 68.4% | 67.3% | +1.1 (n.s.) | CageIQ |
| Title fights | 356 | 66.0% | 69.7% | −3.6 (n.s.) | CageIQ |
| Five-round fights | 694 | 64.7% | 67.8% | −3.1 (n.s.) | CageIQ |
| UFC debut involved | 1,528 | 70.3% | 68.5% | +1.8 (n.s.) | CageIQ |
| No debut | 5,578 | 66.1% | 66.5% | −0.4 | CageIQ |
| Polymarket volume < $200k | 439 | 72.2% | — | log loss 0.541 | CageIQ |
| Polymarket volume ≥ $200k | 439 | 69.5% | — | log loss 0.607 | CageIQ |

- **Title and five-round fights:** favourites under-perform their price by about 3 points in CageIQ's data, and Miller's dissertation reports about −11% returns on title-fight favourites. Two sources point the same way, but neither is significant after multiple-comparison correction. Treat as a hypothesis.
- **Women's bouts:** Miller & Nichols flag favourites as promising; CageIQ's +1.1 points is not significant.
- **High-profile fights are harder**, not easier: log loss is 0.607 on high-volume fights against 0.541 on low-volume ones, because marquee fights are matched more evenly.
- **Weight class: I found no trustworthy published breakdown** of favourite win rate or market log loss by division. Betting-content sites quote figures (for example "flyweight favourites 30–8–1 since 2020") with no method and tiny samples. This is a gap we should fill from our own database.
- **Opening vs closing:** the close is better by about 0.012–0.021 log loss and 2.4 points of accuracy (fightline dev window, 1,975 fights: 0.6204 → 0.6086; CageOracle: 0.620 → 0.599). The median move is 5.3 probability points and 13% of fights change favourite.

### 1.5 What leak-free models achieve

| Project [all PRAC] | Test fights | Window | Model | Acc. | Log loss | Market on same fights |
|---|---|---|---|---|---|---|
| fightline-ml | 4,636 | 2016–2026 | Elo | 55.4% | 0.6849 | 66.7%, 0.6063 |
| fightline-ml | 4,636 | 2016–2026 | LightGBM, point-in-time features | 57.6% | 0.6796 | same |
| mma-prediction | 4,856 | 2018–2025 | Elo | — | 0.6827 | — |
| mma-prediction | 4,856 (3,310 with odds) | 2018–2025 | XGBoost + neural blend | 62.0% | 0.6459 (0.6463 on odds subset) | 0.6099 |
| mma-predict (Octagon Odds) | not stated | 2024-01 → 2026-10 | Elo / Glicko-2 alone | 55.7% / 57.2% | 0.677 / 0.679 | not measured |
| mma-predict | same | same | logistic regression / stacked | 64.5% / 65.3% | 0.633 / 0.632 (AUC 0.69) | not measured |
| Sadineni | 1,200 | 2023-06 → 2026 | LightGBM + XGBoost + LR stack, 87 features | 64.4% | 0.632 | 70.2%, 0.582 |
| ufc-market-efficiency | 1,645 | 2023–2026 | XGBoost + Elo + isotonic | 61.8% | 0.654 | 70.0%, 0.583 |
| Bernal | 1,141 | not stated | CatBoost + Bayesian skill | 65.6% | 0.623 | 69.5%, 0.582 |
| UFC_Prediction_2022 | 1,877 (503 with odds) | 2023 → 2026-08 | logistic regression, 82 features | 64.0% | 0.6314 (0.6236 on odds subset) | 0.6015 |
| CageIQ model | 878 | 2024–2026 | undisclosed, no odds | 65.7% | 0.627 | 70.8%, 0.574 |
| Holmes et al. [PR] | 327 | 2018 | Markov-chain simulation | 61.8% | — | 61.2% |

Sources: as in §1.1, plus [mma-predict](https://github.com/arjunpaipdx-cell/mma-predict) and [UFC_Prediction_2022](https://github.com/alexchandler100/UFC_Prediction_2022).

The picture is consistent across seven independent projects:

- **Elo alone barely beats a coin flip in log loss** (0.68 vs 0.693).
- **A well-built stats model lands at 0.63–0.65**, roughly half-way between a coin and the close.
- **The close is 0.035–0.075 better**, and 4–9 points more accurate.
- **A strong stats model is close to the opening line** (0.63 vs 0.62). [DERIVED] Matching the opener is a realistic stretch goal; matching the close with public stats is not.

### 1.6 Does anything public beat the closing line?

No standalone model does. The claims that come closest:

- **Sadineni blend:** 0.577 vs 0.582 on 1,200 fights; paired bootstrap CI for the gain [+0.0007, +0.0093]. No recalibrated-market control, so some of this may be the FLB slope fix.
- **fightline-ml blend:** −0.0009, and no better than the recalibrated market.
- **mma-prediction:** ten pre-registered looks for an edge over the market, ten losses. A closing-line add-on test gave −0.0006 against a noise floor of 0.0008.
- **Onggo:** Brier 0.19915 vs market 0.20238. But the "model" includes the no-vig market probability as its dominant feature, its bet filters (excluding heavyweight and women's fights, edge threshold) were chosen after looking at the same bets, and simulated ROI was +5.15% on 584 bets with a 95% CI of −6.7% to +10.3%.
- **Bernal:** headline ROI +10.9% on 1,141 fights, but the model is worse than the market on every predictive metric, bankroll outcomes varied 37-fold across random seeds, the author's own audit later found feature leakage, and the live Kalshi record after May 2026 was −30.3% on 60 bets.
- **Holmes et al. [PR]:** flat-stake ROI +10.2% on 327 bets in 2018. Odds came from BestFightOdds across several books; the sample is one year and the authors tuned a value threshold on a validation set. This is the only peer-reviewed positive result and it is far too small to be conclusive.
- **Miller & Nichols [PR]:** few statistically significant positive out-of-sample returns.

Private information does exist. CageOracle reports that about 150 of roughly 54,000 Polymarket accounts beat Pinnacle's close on later fights ([source](https://cageoracle.com/research/sharpest-ufc-bettors-polymarket)). But there is no evidence that it lives in public box-score statistics.

### 1.7 Inflated numbers to disregard

| Claim | Why it does not count |
|---|---|
| 75.2% accuracy (James et al. 2019, 2,831 bouts) and 76.3% (James et al. 2017) [PR] | Classify the winner from **in-fight** statistics of the same bout, with a random 20% split. These describe outcomes; they do not forecast them. |
| 66.71% (Yan et al., ACM ICIIP 2024), as characterised by a citing repo | Reported to use no temporal split. I did not read the paper. |
| 68.45% on 2023–2026 ([jdanielbcosta](https://github.com/jdanielbcosta/ufc-predictor)) | Uses the odds-implied probability as a feature, then claims to beat academic benchmarks. The market alone scored about 70% on that window. No market comparison on the same fights. |
| 70% "Bayesian model" ([KTH thesis](https://kth.diva-portal.org/smash/get/diva2:1878726/FULLTEXT01.pdf)) | Twenty test fights. The 95% interval is roughly 46–88%. |
| 69.0%, log loss 0.610 on a 500-fight holdout ([the-fight-model](https://github.com/vibescodesonly/the-fight-model)) | Not obviously leaky, but n = 500 gives ±4 points, a single holdout was used, and there is no market comparison. Its own six-fold walk-forward shows 59.5–67.2%. |
| Kaggle notebooks on `ufc-master.csv` or similar reporting 70%+ | Typically random splits, pre-aggregated averages, red-corner label artefacts (§4.2), and sometimes odds as a feature. |

fightline-ml documents a real leak in its own first run: static height, reach and age read from today's fighter table improved dev-window log loss from 0.737 to 0.668. The attributes are not "future" in themselves; their **presence** correlates with career length, because profiles are filled in for fighters who lasted.

---

## 2. Rating systems

### 2.1 What has been tried

| System | MMA-specific findings | Source |
|---|---|---|
| Elo, standard | FightMatrix: K = 170, start 1000 (all of pro MMA, not just UFC). Community UFC implementations use K from 32 to 100. | [FightMatrix FAQ](https://www.fightmatrix.com/faq/), [414thousand](http://414thousand.blogspot.com/2016/11/creating-elo-rating-system-for-ufc.html) |
| Elo, modified | FightMatrix: K = 275 for a fighter's first three fights, then 155; fractional outcome scores (split decision 0.67, majority 0.833, other wins 1.0); 15-point continental home adjustment; DQs and one-round technical draws ignored. | [FightMatrix 2018](https://www.fightmatrix.com/2018/07/30/elo-rating-updates/) |
| Elo, tuned on UFC | mma-prediction: K = 64 for the first five UFC fights then 48, grid-searched on pre-2020 log loss; KO/submission wins get a 1.4× update. Result: log loss 0.6827. (Parameter values come from a search summary of the repo; the README itself does not list them.) | [mma-prediction](https://github.com/dylanmryan/mma-prediction) |
| Outcome-value tuning | FightMatrix tuned on 2010–2019 fights where both fighters had 4+ prior fights. Best-predicting values: split decision ≈ 0.55, majority ≈ 0.61, unanimous ≈ 0.91, finishes 1.0. These match scorecard arithmetic (a 29–28, 28–29, 29–28 split is 5/9 ≈ 0.556). Ignoring DQs predicted slightly better than scoring them. | [FightMatrix 2019](https://www.fightmatrix.com/2019/09/18/tuning-glicko-what-i-learned-confirmed/) |
| Glicko-1 | FightMatrix: starting and maximum RD 230. RD "has little effect on MMA results". | same |
| Glicko-2 | FightMatrix: the volatility term was "useless for MMA" and dropped. mma-predict: Glicko-2 alone 57.2% / 0.679 vs Elo 55.7% / 0.677, and it received a negative stacking weight (−0.08). fightline-ml: adding Glicko-2 features made log loss worse by 0.0025. Sadineni: Glicko tested and rejected. | above, [Glicko-2 spec](http://www.glicko.net/glicko/glicko2.pdf) |
| WHR | FightMatrix runs about 60 passes over all MMA history. Its author calls it "an incredible system to take a look at the past" that "probably isn't a viable ranking system". No accuracy figures published. | [FightMatrix 2020](https://www.fightmatrix.com/2020/06/23/whr-and-how-it-really-differs-from-elo-glicko/), [Coulom 2008](https://www.remi-coulom.fr/WHR/WHR.pdf) |
| Bradley–Terry (static, Bayesian) | Holmes et al. benchmark: 54.1% on 327 fights in 2018, vs 61.8% for their Markov model. | [Holmes thesis](https://livrepository.liverpool.ac.uk/3166169/1/201232216_May2022.pdf) |
| Hidden skill inside a feature model | UFC_Prediction_2022 tried nine Bayesian designs; the best one **dropped** the latent fighter-skill term. Onggo: Elo, strength-of-schedule and layoff features overfit on top of a market-aware model. | [UFC_Prediction_2022](https://github.com/alexchandler100/UFC_Prediction_2022) |
| TrueSkill / TrueSkill Through Time | No UFC evaluation found. | [TrueSkill](https://www.microsoft.com/en-us/research/publication/trueskilltm-a-bayesian-skill-rating-system/), [TTT](https://www.microsoft.com/en-us/research/publication/trueskill-through-time-revisiting-the-history-of-chess/) |

FightMatrix's own summary after years of tuning: no system has predicted outcomes "beyond a success rate in the high 60s". That figure covers all professional MMA, where regional mismatches are easier to call than UFC fights.

### 2.2 Why ratings are weak in the UFC, and what follows

[DERIVED / JUDGMENT]

- **Few observations per fighter.** A fighter gets two or three UFC fights a year and many careers last under five fights. Ratings never converge.
- **Assortative matchmaking.** The UFC matches fighters of similar standing, so rating differences are compressed and results are close to coin flips conditional on rating.
- **Cold start.** Every fighter arrives with real skill that a UFC-only rating cannot see. mma-prediction found that its "external" block (pre-UFC career, nationality, notice, weigh-in tables) was the only one of eight feature blocks to clear its acceptance bar (−0.0034 log loss). CageOracle reports that newcomers from five Russian and Gulf promotions won 59.8% of their early UFC fights against 50.3% for same-year peers, and beat closing odds by 15 wins in 224 fights ([source](https://cageoracle.com/research/which-leagues-send-the-best-ufc-fighters)).
- **Analogy from tennis.** Even with dozens of matches per player per year, Elo reaches about 70% against the bookmakers' 72% ([Kovalchik 2016](https://doi.org/10.1515/jqas-2015-0059)), and Elo, Glicko and Gaussian-process models differ only slightly in log loss ([Ingram 2019](https://arxiv.org/abs/1902.07378)).

Design implications:

1. Expect every rating variant to land within about ±0.005 log loss of the others, around 0.675–0.685. Choose on simplicity, then stop tuning.
2. The valuable choices are **the prior for newcomers** and **the update size early in a career**, not Glicko-2 volatility or WHR smoothing.
3. Use fractional outcome scores for decisions (split ≈ 0.55, majority ≈ 0.61, unanimous ≈ 0.9). This is cheap and has direct tuning evidence.
4. Handle inactivity through growing uncertainty (Glicko RD, or a variance term in a dynamic Bradley–Terry model, e.g. [time-varying BT in Stan](https://www.ncbi.nlm.nih.gov/pmc/articles/PMC8136743/)). Do not decay the mean; §3 shows layoffs are close to neutral once priced.
5. Weight classes: keep one global rating plus a feature for a weight-class change. I found no evidence for per-division ratings; UFC_Prediction_2022 found fully separate division models were its worst variant (0.6396 vs 0.6314).
6. WHR and smoothed TrueSkill-Through-Time are **retrospective** estimators. If used, they must be refit as-of each prediction date, never read from a single full-history fit.
7. Treat ratings as one feature among many. They carry little that a good feature model does not already have.

---

## 3. Feature engineering: evidence for predictive value

The most useful test is not "does X correlate with winning" but "does X predict winning beyond the closing price". Features that the market already prices can still help a stats-only model reach the market; features the market under-prices are the only source of edge.

### 3.1 Evidence table

| Feature | Raw effect | Beyond the market? | Sources |
|---|---|---|---|
| **Age difference** | Younger fighter wins 57.4% of 7,881 fights; 67.3% at an 8+ year gap. Win rate by age band: under 25, 57.0%; 30–34, 48.3%; 35–37, 42.5%; 38+, 34.9%. Winners average 0.82 years younger (2,229 bouts) [PR]. | **Yes, the best-replicated mispricing.** Younger fighter beats the close by +2.5 points (CI +1.4 to +3.6; n = 6,496), still +2.5 in 2023–2026. Fighters 38+ run −3.9 points vs price. Miller & Nichols independently report youth is not fully priced. In Onggo's permutation test, age difference is the second most important feature after the market price. | [CageIQ age](https://cageiq.app/research/ufc-age-win-rate/), [Kirk 2023](https://doi.org/10.1080/02701367.2023.2252473), Miller & Nichols |
| Age × division | Knockdowns suffered per head strike rise 28% by age 29–30 and 44% by 35–36; takedown success falls 22%. KO losses double from the mid-20s to late 30s; submission losses stay near 10%. No study tracks individual fighters longitudinally, so these are cross-sectional and subject to survivorship. | Not tested. | [CageOracle age](https://cageoracle.com/research/what-age-takes-from-ufc-fighters), [decline](https://cageoracle.com/research/when-do-ufc-fighters-decline) |
| **Pre-UFC background** | See §2.2: feeder promotion and pre-UFC record carry signal for a fighter's first five fights. | Partly: Russia/Gulf newcomers beat the close. | CageOracle leagues, mma-prediction |
| **UFC debut** | Debutants win 41.7% vs veterans (1,704 fights); 44.9% since 2020. | No: −1.9 points vs price (CI −4.4 to +0.6). But stats models are much worse here: CageIQ's own model scores 61.9% on debut fights against the market's 70.0%. | [CageIQ debut](https://cageiq.app/research/ufc-debut-win-rate/) |
| Reach | Longer reach wins 52.3% of 6,632 fights; 59.7% at 7+ inches. Strongest at heavyweight (59.7%) and light heavyweight (55.9%); absent or reversed at flyweight and women's strawweight. Kirk: arm span helps at heavyweight only. | No: +0.5 points overall; +4.6 at 7+ inches (CI −0.4 to +9.5; n = 331). | [CageIQ reach](https://cageiq.app/research/ufc-reach-advantage/), Kirk 2023 |
| Stance | Southpaws win 53.5% vs orthodox (2,403 fights), fading from 57.9% in 2000–2009 to 52.3% since 2020. Peer-reviewed work is mixed to null. | No: +1.6 points vs price (CI −0.5 to +3.6). | [CageIQ stance](https://cageiq.app/research/ufc-southpaw-vs-orthodox/), [Baker & Schorer 2013](https://www.ncbi.nlm.nih.gov/pmc/articles/PMC3834302/) |
| Layoff | Win rate 52.3% under 6 months, 50.8% at 6–12, 44.0% at 12–18, 36.3% at 18–24, 45.1% at 2+ years (14,432 fighter-fights). | Mostly priced: fighters out a year or more run −1.8 points (CI −4.3 to +0.7). The 18–24 month band shows −9.0 (n = 226), but the pattern is non-monotonic and likely noise. | [CageIQ ring rust](https://cageiq.app/research/ufc-ring-rust/) |
| Short notice | Replacements win 38.7% of 1,219 fights; 16% with 7 days' notice or less (n = 50). | Priced overall (−0.5). At ≤ 7 days: −16.3 points (CI −29.0 to −3.6; n = 47). Notice length is unknown for 75% of replacement fights. | [CageIQ short notice](https://cageiq.app/research/ufc-short-notice-replacement-win-rate/) |
| Prior KO losses | KO-loss rate in the next fight: 13.2% with no prior UFC KO loss, 18.5% with one, 23.2% with two, 26.1% with three or more. After a KO loss, odds of another KO are about 1.5× (CI 1.3–1.75) after adjusting for price, weight class and opponent power. | Win probability: no (+0.1 points in every group). **Method of loss: yes.** | [CageIQ KO](https://cageiq.app/research/ufc-knocked-out-next-fight/) |
| Home country | Outside the US, the home fighter wins 58.0% of 1,000 fights. Brazil 64.6%. | Weak: +2.3 points (CI −0.7 to +5.3); Brazil +6.2 (CI +1.0 to +11.3), not corrected for multiplicity. Split decisions show no home lean (49% of 100). | [CageIQ home](https://cageiq.app/research/ufc-home-advantage/) |
| Travel | Miller & Nichols report travel advantages are not fully priced. | Reported yes; abstract only. | Miller & Nichols |
| Missed weight | 44% win rate after missing weight (331 fights). | Not reported. Only known after the weigh-in. | [CageIQ index](https://cageiq.app/research/) |
| Hype | The more-viewed fighter on Wikipedia wins 52.8% (3,043 fights). No study measures a "fame tax" in prices. | Unknown. | CageIQ index, [AgentMMA](https://agentmma.com/mma-lab/ufc-public-betting-bias) |
| Leg kicks, pace, fatigue | Fighters who absorb 10+ leg kicks in rounds 1–2 are knocked down in round 3 7.2% of the time vs 4.2%. | In-fight finding; pre-fight value untested. Onggo's fatigue and mileage features were null. | [CageOracle](https://cageoracle.com/research/do-leg-kicks-pay-off-ufc) |
| Cage size | Smaller (25 ft) cage: more finishes. Kuhn (2005–2012 UFC and WEC), Gift (2001–2015; fights about 1:04 shorter), and 2020 Apex data (56.3% finishes vs 40.1% in the preceding 107 fights; submissions 24.3% vs 12.6%). Small samples, confounded by era and card quality. | Relevant to method and duration, not to who wins. | [Sherdog](https://www.sherdog.com/news/articles/The-Big-Picture-Small-Cages-and-Squash-Matches-173503) (secondary) |
| Altitude | Anecdote only (Mexico City, Denver, Salt Lake City). No credible quantitative study. | Unknown. | — |
| Judges | 12,033 scorecards: none of 21 busy judges is an outlier; split decisions fell from 21% to 13% of decisions. Judges favour striking over grappling in close rounds [PR]; evidence of home and ranking bias [PR]. The winner landed fewer significant strikes in 21% of decisions. | Judge identity is unlikely to help. Style-for-decisions (volume striking) may. | [CageOracle judges](https://cageoracle.com/research/ufc-judges-compared), [Feldman 2020](https://trace.tennessee.edu/jasm/vol12/iss2/5), [Holmes thesis ch. 4](https://livrepository.liverpool.ac.uk/3166169/), [Gift 2018](https://ideas.repec.org/a/sae/jospec/v19y2018i8p1147-1173.html) |
| Matchup effects | In 194 rematches the first-fight winner won 59%; the matchup effect is estimated at two-thirds the size of the skill gap. | Suggests real style interactions, but every attempt to model them (clusters, archetype matrices) has been null (below). | [CageOracle](https://cageoracle.com/research/why-mma-is-hard-to-predict) |

I found no credible quantitative evidence on **weight-class changes** or **altitude**. Both need our own analysis.

### 3.2 Ablation evidence from leak-free pipelines

| Feature family | Result | Project |
|---|---|---|
| Opponent-adjusted statistics | +0.0110 log loss (worse) | fightline-ml |
| Recency-weighted statistics | +0.0080 (worse); rejected by Sadineni; null for Onggo (5-year half-life) | three projects |
| Style matchups / clusters | +0.0063 (worse); rejected by Sadineni; null for Onggo (43% of fights lacked style vectors) | three projects |
| Decline / accumulated damage | +0.0065 (worse); "no signal" in mma-prediction; null for Onggo | three projects |
| Glicko-2 | +0.0025 (worse) | fightline-ml |
| Last-three-fights form | worse | Onggo |
| Strength of schedule | **−0.003 to −0.004** (better), small but consistent across two model classes | mma-predict |
| Pre-UFC and external tables | **−0.0034** (better), the only block of eight to clear its bar | mma-prediction |
| Weekly rankings | neutral to negative | mma-prediction |
| Fighter-order symmetry | **−0.0083** (better; CI −0.0195 to +0.0024) | fightline-ml |
| Training on a shorter history (last 8 years, or 2001+ only) | worse by 0.012–0.015 | fightline-ml |

Caveats: fightline-ml's base model is weak (0.68), so its nulls are less informative than they look, and each ablation was run on about 1,700 fights where a 0.005 difference is inside the noise. The safe reading is that **no engineered family has a large effect**, most are within noise, and the gains that do replicate come from better priors on fighter quality (strength of schedule, pre-UFC data), not cleverer transforms of box scores.

### 3.3 Practical guidance on statistics features

[JUDGMENT, informed by the above]

- **Recompute everything from per-fight rows as-of the fight date.** Never use the career averages shown on a fighter's ufcstats profile (SLpM, Str. Acc., SApM, Str. Def., TD Avg., TD Acc., TD Def., Sub. Avg.) or the profile's win–loss record; they are today's values.
- **Rates per minute with empirical-Bayes shrinkage** toward the division mean, with shrinkage strength tied to minutes fought. Several projects do this (mma-predict, the-fight-model); it is the standard cure for one-fight samples.
- **Use both sides:** landed and absorbed, attempted and defended. Differentials (A's offence minus B's defence) are the natural inputs to a symmetric model.
- **Core set:** significant strikes landed and absorbed per minute, accuracy and defence, knockdowns scored and suffered per 15 minutes, takedown attempts, accuracy and defence, control-time share, submission attempts, share of strikes by target and position.
- **Career vs recent:** the ablations favour career-level shrunk averages over heavy recency weighting. Test a mild exponential half-life (several years) but expect a small effect.
- **Debutants:** explicit indicator, UFC-fight count, and a prior from pre-UFC data. Never impute with population means computed over the full history. Expect a large accuracy gap to the market on these fights.
- **Availability decay.** mma-prediction found its "notice" feature was 100% unknown on 2026 fights and its external block 53% unknown. A feature that exists in historical data but not at inference time is a train/serve skew trap. Every feature needs an as-of availability audit.

---

## 4. Model classes

### 4.1 What the evidence says

- **Logistic regression is competitive with boosting.** mma-predict: LR 0.633, XGBoost 0.638. UFC_Prediction_2022: LR had the best probability scores of all families tried. mma-prediction: XGBoost 0.6487 and a neural ensemble 0.6488. The exception is fightline-ml, where LR was 0.0058 worse than LightGBM.
- **Blending two different families gives a small real gain.** mma-prediction: 0.6459 for the blend against 0.6487 for each member (members correlate 0.85). Sadineni: bagging five LightGBM seeds improved CV from 0.6571 to 0.6535.
- **Bayesian hierarchical models have not beaten plain LR.** UFC_Prediction_2022: best hierarchical 0.6347 vs LR 0.6314; group-wise shrinkage tied (0.63132 vs 0.63138, far inside noise).
- **Neural and sequence models:** no evidence of a gain over trees. With about 8,000–9,000 decisive fights in total, capacity is not the binding constraint.
- **Generative simulation** (Holmes et al.: a Markov chain over fight states driven by 13 Bayesian GLMs) matched the bookmaker on 327 fights and yields method and round probabilities for free. It is the most principled route to §7, but costly to build.
- **Market-anchored residual models** (start from the logit of the market price and learn a small correction) are where every reported improvement over the close comes from. The stacker weights fightline-ml learned are telling: market log-odds 1.00–1.10, model log-odds 0.04–0.08.
- **Decorrelation from the bookmaker** ([Hubáček et al. 2019](https://doi.org/10.1016/j.ijforecast.2019.01.001)) is a betting-profit technique from basketball. It is irrelevant to calibrated forecasting and I would not pursue it.

### 4.2 Fighter order and the red-corner leak

- In raw datasets the red corner wins about 56–58% of the time, because the red corner is assigned to the champion, the higher-ranked fighter or the favourite. A 2023–2026 "always red" baseline scored 55.7% ([jdanielbcosta](https://github.com/jdanielbcosta/ufc-predictor)).
- Worse, some scrapes list the winner first. One public project working from a Kaggle-derived dataset reports that 1,229 of 1,244 pre-2010 fights were recorded as red wins, and another reports a 99.17% red win rate before 2010 against 57.66% after. These figures come from a search summary of several repositories (among them [FIGHTIQ](https://github.com/Manishmarri11/FIGHTIQ) and [UFC_Predict_Winners](https://github.com/CIscusHabiscus/UFC_Predict_Winners)); I did not confirm which repository states which number. Check our own raw data for the artefact directly.
- A model trained on raw order learns "red wins" as a proxy for the market, which inflates accuracy in a way that looks legitimate.

Standard remedy, used by every serious project:

1. Build antisymmetric features (differences, or A-features and B-features that swap).
2. Train on both orientations of every fight, or on a random orientation.
3. Predict both orientations and average, so that P(A beats B) = 1 − P(B beats A).
4. Keep both orientations of a fight in the same fold.

fightline-ml found symmetry was its only adopted improvement (−0.0083). A logistic regression on differences with no intercept is symmetric by construction.

One caution: Onggo found mirror augmentation "catastrophic" in a model deliberately oriented favourite-versus-underdog with the market price as a feature. Symmetry is right for a stats-only model; a market-anchored model should be symmetric around the market logit instead.

Corner assignment itself can be a legitimate, weak pre-fight feature (it encodes the promoter's view), but only if it is known at prediction time and evaluated as an explicit feature, not absorbed through row order.

### 4.3 Calibration under temporal validation

- **Stats-only models tend to be mildly over-confident.** mma-prediction deploys a temperature of 1.15 and found no calibration band needed repair (best possible gain 0.0004).
- **Isotonic regression is dangerous at this sample size.** fightline-ml's isotonic calibrator emitted 26 predictions of exactly 0 or 1 on the evaluation set, six of them wrong, which makes log loss infinite; it had to be clipped to [0.01, 0.99]. This matches the classic finding that isotonic over-fits below roughly a thousand calibration samples ([Niculescu-Mizil & Caruana 2005](https://www.cs.cornell.edu/~alexn/papers/calibration.icml05.crc.rev3.pdf)).
- **Method choice barely matters.** Platt, isotonic and no calibration were within 0.002 of each other in fightline-ml. Per-segment isotonic was worse than a single calibrator for Onggo.
- **Calibration can leak.** The calibrator, blend weights, early-stopping round and decision thresholds must be fit on data strictly before the test window. Bernal found that early stopping on the validation set used to judge profit flipped simulated ROI from +2.9% to −8.3%.

Recommendation [JUDGMENT]: one- or two-parameter calibrators (temperature, Platt, or [beta calibration](http://proceedings.mlr.press/v54/kull17a.html)), fit on out-of-fold predictions from an expanding window, with probabilities clipped to about [0.02, 0.98]. Report ECE alongside log loss, but treat ECE as a diagnostic only ([Guo et al. 2017](https://arxiv.org/abs/1706.04599)); a base-rate forecaster is perfectly calibrated and useless.

---

## 5. Evaluation methodology

### 5.1 Splits

- **Expanding-window walk-forward**, refit at a fixed cadence (yearly or quarterly), predicting only fights after the refit date. Used by all credible projects.
- **Three nested periods:** a development window for design decisions, a selection window for acceptance tests, and a final window that is scored once. fightline-ml (dev 2010–2015, eval 2016–2026) and UFC_Prediction_2022 (design on 2019–2022, frozen test on 2023–2026) are good templates.
- **Purging and embargo** (López de Prado, *Advances in Financial Machine Learning*) matter less here than in finance because labels resolve on fight night. The MMA equivalents are: update all state only after an event completes; never split an event across folds; keep both orientations of a fight together.
- **Same-card independence:** fightline-ml measured residual correlation across 24,069 same-card pairs at +0.0013. Fights are close to independent, but resample by event anyway.

### 5.2 Metrics

- **Primary: log loss.** Strictly proper and sensitive to over-confidence ([Gneiting & Raftery 2007](https://doi.org/10.1198/016214506000001437)).
- **Secondary: Brier score**, with its reliability–resolution decomposition.
- **Diagnostics:** reliability diagram with intervals, ECE, AUC (discrimination independent of calibration), accuracy (sanity check only; it is not a proper score).
- **Always report the market on the identical fights**, and the paired difference.
- **Slices:** era, weight class, gender, debut involved, scheduled rounds, title fight, and market-probability band.

### 5.3 Uncertainty and model comparison

- **Paired event-level bootstrap** of the per-fight loss difference; report the 95% interval and the share of resamples favouring each model.
- **Diebold–Mariano-style test** on the per-fight loss differential ([Diebold & Mariano 1995](https://doi.org/10.1080/07350015.1995.10524599)); with near-independent fights this reduces to a paired t-test clustered by event.
- **Noise floors.** mma-prediction measured seed-to-seed standard deviation of log loss at 0.0001 (blend) to 0.00125 (single XGBoost fit), and a harness floor of 0.0044; it concluded its original 0.003 acceptance bar was too low. Measure ours before setting bars.
- **Multiple comparisons.** Judge the best of N variants against σ·√(2 ln N), or use Bonferroni. Pre-register acceptance bars. fightline-ml's headline p = 0.048 became 0.145 after adjustment.
- **Control experiments:** recalibrated market (slope fix only), shuffled labels, and the leak tests in §8.3.

### 5.4 Minimum sample sizes

[DERIVED from confidence intervals reported by the projects above]

| Question | Per-fight SD of the loss difference | Detectable gap | Fights needed (80% power, α = 0.05) |
|---|---|---|---|
| Stats-only model vs market | ≈ 0.33 | 0.03 | ≈ 950 |
| Stats-only model vs market | ≈ 0.33 | 0.01 | ≈ 8,500 |
| Two similar stats models | ≈ 0.05–0.10 | 0.005 | ≈ 800–3,100 |
| Market + model blend vs market | ≈ 0.03–0.08 | 0.002 | ≈ 1,800–12,500 |

For accuracy, the 95% half-width is ±4.1 points at n = 500, ±2.9 at 1,000, ±2.1 at 2,000 and ±1.4 at 4,600. The UFC produces about 450–490 priced fights a year, so:

- Showing a stats model is 0.03 worse than the market takes two years of fights.
- Showing a blend is 0.002 better than the market takes most of the modern odds history.
- **A prospective record needs years, not months.** mma-prediction's 57 graded prospective fights gave an accuracy interval of 46–72%.

### 5.5 Simulated betting ROI

ROI is a product metric at most, never a model-selection metric.

- **Variance.** A unit bet near even odds has a return SD of about 1.0 (more on underdogs). ROI over 500 bets has a standard error of 4.5 points or more; detecting a true +3% edge with 80% power needs roughly 8,700 bets. [DERIVED] Onggo's 584 bets gave a CI of −6.7% to +10.3%.
- **Fragility.** Bernal: bankrolls ranged 37-fold across seeds. Onggo: a one-point shift in the assumed price moved returns by four points. ufc-market-efficiency: larger claimed edges produced worse realised returns (−17.1% in the 10–15% edge bucket).
- **Selection bias.** fightline-ml's parlay study: the model's top-ranked parlays had a predicted EV of +632% and a realised ROI of −50.6%. Picking the bets where the model disagrees most with the market selects the model's errors.
- **Price realism.** Backtests should use prices obtainable at the time the prediction was made, at a named book, with vig and limits. "Best closing price across books" is optimistic. Opening lines are softer but limits are low and they move 5 points on median.
- **Closing-line value** is a lower-variance proxy for edge than realised profit. fightline-ml's pre-registered test found the market moved **away** from its model's picks on average (−0.0102), i.e. no CLV.

### 5.6 Draws, no-contests, DQs and overturned results

[JUDGMENT, consistent with practice in the cited projects]

- **Scoring:** exclude draws and no-contests from binary metrics, and report the count (34 of 6,824 priced fights in fightline-ml; CageIQ also drops exact pick'ems).
- **Sportsbook settlement:** moneylines are settled on the result announced in the cage; draws and no-contests are refunded under most house rules, and later overturns do not change settlement. A betting simulation should follow the announced result.
- **Rating updates:** treat a draw as 0.5. Skip no-contests caused by accidents. FightMatrix found ignoring DQs predicts slightly better than counting them.
- **Overturned results** (for example a win changed to a no-contest after a failed drug test): the in-cage performance is informative about skill, so use the original result for features, flagged, and the official result at the time for scoring. Note that ufcstats shows the current official result, so the original must be recovered from another source or an archive.
- **Statistics from draws and no-contests** (strikes, takedowns, minutes) are real and should feed rate features.

---

## 6. LLMs for sports prediction

### 6.1 Evidence

| Study | Design | Result |
|---|---|---|
| [WC2026-Agents](https://arxiv.org/abs/2607.17765) (preprint) | Four frontier models, all 104 matches of the 2026 World Cup, played after training cutoffs | No agent beat the market's Brier score. A flat stake on the market favourite out-earned all four. The agents issued the same top pick in 92% of matches. Betting ROI ranged −18% to +10%. |
| [WorldCup Arena](https://arxiv.org/abs/2608.04008) (preprint) | Six frontier models with web search, predictions logged before each kickoff | 63.9% accuracy, about the same as backing the favourite, "which is what they usually did". Models agreed with each other far more often than they were right; majority vote added nothing. Accuracy fell in the closest matches, where the dossiers were richest. |
| [Halawi et al. 2024](https://arxiv.org/abs/2402.18563) | Retrieval-augmented LLM on questions published after the model cutoff | Near the human crowd aggregate, ahead in some settings. |
| [ForecastBench](https://arxiv.org/abs/2409.19839); [FRI update](https://forecastingresearch.substack.com/p/introducing-the-brier-index) | Continuously refreshed questions | Superforecasters still lead: difficulty-adjusted Brier 0.086 vs 0.103 for the best LLM in early 2026. LLMs trail most on market-sourced questions. |
| [CageOracle expert picks](https://cageoracle.com/research/ufc-expert-picks-graded) [PRAC] | 4,106 picks by 167 human experts on 13 UFC cards | Majority pick won 67% against 70% for favourites. Experts' underdog picks won 25% against 39% implied. |

I found no rigorous, post-cutoff evaluation of LLM forecasting on MMA specifically. Extrapolating from football: frontier LLMs with search converge on the market favourite, do not beat the market's probabilities, and do not diversify one another. Human MMA pundits, whose writing is what an LLM would retrieve, are worse than the closing line.

One study reports that LLM sentiment features improved football betting models ([Samuel et al. 2025](https://sentic.net/sentire2025samuel.pdf)), but the search summary indicates sentiment was scored from **post-match** commentary, which would be a leak. I did not verify this in the full text.

### 6.2 The pretraining-leakage problem

- An LLM asked about a fight before its training cutoff may simply remember the result. "Pretend you don't know" prompts do not fix this ([Sarkar & Vafa, ICML 2025](https://icml.cc/virtual/2025/48685)).
- Paleka et al. ([Pitfalls in Evaluating Language Model Forecasters](https://arxiv.org/abs/2506.00723)) list the traps. The ones that apply to us:
  - **Unreliable cutoff dates.** Treat the model's release date as the upper bound on its knowledge and add a buffer of months.
  - **Leaky retrieval.** Date-restricted search returns pages that were edited later (Wikipedia, Sherdog and Tapology fighter pages all show the current record), and ranking is trained on later data.
  - **Logical leakage.** A question set built from fights that happened reveals that the fight was not cancelled.
  - **Piggybacking.** A model that retrieves the odds and repeats them "matches the market" trivially. Measure edge over the market with the market explicitly provided.
  - **Accuracy is not a proper score;** Brier scores are not comparable across base rates.
  - **Narrowing windows.** The gap between cutoff and release is short, so few resolved post-cutoff fights exist for any given model.
- Comparing pre-cutoff and post-cutoff scores does not cleanly identify leakage, because models also simply know more context about periods near their cutoff ([Zhang & Stadie 2026](https://arxiv.org/abs/2608.02985)).
- The only fully clean designs are (a) evaluation solely on fights after the model's release, and (b) models trained with a hard date cutoff ([He et al. 2025](https://arxiv.org/abs/2502.21206)), which do not exist at frontier quality.

### 6.3 Implications for AgentPredictMMA

[JUDGMENT]

1. **Do not backtest LLM predictions on historical fights and report the result as skill.** Any such number is contaminated. Label it as a retrospective sanity check at most.
2. **Evaluate LLM components prospectively only**, with predictions timestamped and committed before the event, per model version. At about 40 fights a month, a meaningful comparison takes a year or more (§5.4).
3. **Use the LLM as an extractor, not an oracle.** Its plausible value is turning timestamped pre-fight text into structured features the statistics cannot see: short-notice status and days of notice, injury or camp changes, weight-miss history, opponent changes. Each extracted fact must carry a source timestamp earlier than the prediction time. Note the feature-decay result in §3.3: these are exactly the features that are missing historically, so their value can only be measured going forward.
4. **Test the claim directly:** stats model vs stats model plus LLM-derived features, on the same prospective fights, with the market provided to both. The null hypothesis, supported by the football studies, is no gain.
5. **Keep narrative and probability separate.** LLM-written analysis is a user-experience feature. The published probability should come from the calibrated statistical model unless and until the LLM component earns its place prospectively.

---

## 7. Method-of-victory and round modeling

### 7.1 Evidence

| Source | Task | Result |
|---|---|---|
| Holmes et al. [PR] | Six-way result-and-method market (fighter × decision/KO/submission), 327 fights in 2018 | Model 38.84% vs bookmaker favourite 32.72%. The method market carried a 23.38% over-round against 4.25% for the moneyline. |
| mma-prediction [PRAC] | Per-round KO / submission / survive discrete-time hazard, 40,000 simulations per matchup | Joint method-and-round log loss 2.143 vs 2.201 for its previous approach. A plain XGBoost method classifier scored about 0.535 accuracy against a 0.540 "always decision" baseline. The author calls method and round "the weakest part". |
| mma-predict [PRAC] | Finish vs decision | Brier 0.236 vs 0.250 base rate; AUC 0.64; most-likely-method correct 54.3% vs 49.8% for "always decision". |
| the-fight-model [PRAC] | Two-stage: finish vs decision, then KO vs submission on finishes | 52.2% method accuracy given a correct winner (majority baseline 41.7%); submission F1 ≈ 0.33. |
| ufc-market-efficiency [PRAC] | "Goes the distance" | 62% vs 59.5% base rate. |
| [CageOracle round study](https://cageoracle.com/research/can-you-predict-the-round-ufc) [PRAC] | Round of finish, 2,262 three-round fights, 2022–2026, yearly walk-forward | "Always decision" 48.3%; model 50.1%; model blended with closing method props 52.7%. Round-2 calls hit 21%; round-3 calls 6.6% against an 8.0% base rate. Human experts' round calls: 30%. |
| Onggo [PRAC] | Deriving the winner probability from a six-class method head | Betting ROI −27.5% (0 of 5 seeds positive) against +7.1% for the binary head. |
| [CageOracle method props](https://cageoracle.com/research/ufc-favorites-by-decision) [PRAC] | "Favourite by decision" props | +36% return on 683 bets since 2022, +39% in 2025–26 after the rule was chosen on 2022–24. A striking claim from a data-mined rule; treat with suspicion, but the high over-round suggests prop markets are softer than moneylines. |

Base rates: about 51% of UFC fights ended in a finish over 2021–2026 (3,061 fights; [CageIQ](https://cageiq.app/research/ufc-finish-rate-by-weight-class/)); a typical three-round split is roughly 50% decision, 25% round 1, 17% round 2, 8% round 3. Finish rates rise with weight class and are not stationary over time.

### 7.2 Takeaways

- **Whether a fight is finished is modestly predictable** (AUC about 0.64). **How** it is finished is predictable from style and durability. **When** it is finished, beyond "round 1 or not", is close to noise.
- **Keep the winner model separate.** Do not derive the winner probability by marginalising a multi-class head; condition the method model on the winner model instead.
- **Recommended structure [JUDGMENT]:** a discrete-time competing-risks hazard model. For each round r, model P(A wins by KO), P(A by submission), P(B by KO), P(B by submission), P(continue), given survival to r; if no finish occurs, the binary model's decision-conditional probability allocates the decision. Rescale so the marginal winner probability matches the calibrated winner model (mma-predict does exactly this). This gives a coherent joint distribution for all product features: method, round, over/under, goes the distance.
- **Inputs with evidence:** weight class, scheduled rounds, both fighters' finish rates and finished-against rates by method (shrunk), knockdown rates, prior KO losses (1.5× odds of a repeat KO), age (KO vulnerability rises with age), submission attempt rate and opponent's submission defence, cage size.
- **Baselines to beat:** "always decision"; base rates by weight class and scheduled rounds; and closing method props where we have them.
- **Metrics:** multi-class log loss and Brier (ranked probability score for ordered round outcomes), plus per-class reliability. Accuracy against "always decision" is a weak yardstick.
- A full Markov-chain fight simulator in the style of Holmes et al. is the long-term research option; it needs striking and grappling attempt data by position, which ufcstats-style data provides.

---

## 8. Recommended experimental plan

### 8.1 Ordered baselines and experiments

Each step has a pre-registered acceptance bar relative to the previous best, judged on the selection window with an event-level paired bootstrap, after noise floors are measured.

| # | Experiment | Purpose | Expected result |
|---|---|---|---|
| E0 | **Data audit and leak-test suite** (§8.3). Build the as-of feature store; freeze dev / selection / final windows. | Nothing else is trustworthy without it. | All tests green. |
| E1 | **Market benchmark.** Opening and closing lines; proportional, power and Shin de-vig; recalibrated-market control; by era, division, gender, debut, scheduled rounds, price band; cross-check odds sources against each other. | Establish the target on our own fights. Fills the weight-class gap in the literature. | Close ≈ 0.606 (2016–2026), ≈ 0.58 (2023–2026); open ≈ 0.62. |
| E2 | **Naive baselines.** Coin; red corner; younger fighter; more UFC wins; higher prior win rate. | Floors; exposes red-corner leak size. | Red ≈ 56–58%; younger ≈ 57%. |
| E3 | **Rating bake-off, forward-only.** Elo grid (K; larger K for first 3–5 fights; finish multiplier; fractional decision scores; RD-style inactivity uncertainty), Glicko-1, Glicko-2, TrueSkill, time-decayed Bradley–Terry. WHR only as an as-of refit at each walk-forward step. | Pick one simple rating; confirm variants are equivalent. | 0.675–0.685; 55–57%; spread ≤ 0.005. |
| E4 | **Symmetric logistic regression** on differentials: rating, age, UFC fight count, EB-shrunk striking and grappling rates. L2 or L1 penalty, no intercept. | The reference model. | 0.640–0.650; 61–64%. |
| E5 | **Feature families, one at a time** on E4, in the order of §8.2. Measure seed noise first; set the bar above it. | Find what replicates on our data. | Most families null. Hope for −0.003 to −0.005 each from age curves, strength of schedule, pre-UFC priors. |
| E6 | **Gradient boosting** (LightGBM or CatBoost), swap augmentation, both-orientation averaging, fixed iteration count (no early stopping on evaluation data), seed bagging. Then a two-member blend with E4/E5. | Capture interactions; blend for diversity. | Single GBM ≈ LR; blend −0.002 to −0.004. Target 0.630–0.640. |
| E7 | **Calibration study.** None vs temperature vs Platt vs beta vs clipped isotonic, on expanding out-of-fold predictions. | Choose the simplest adequate method. | Differences ≤ 0.002; mild softening (T > 1). |
| E8 | **Bayesian dynamic model** (research track): dynamic Bradley–Terry with covariates, age curve by division, hierarchical newcomer prior by feeder promotion. | Principled uncertainty for newcomers and inactivity. | Parity with E6 at best; value is in uncertainty estimates. |
| E9 | **Market-anchored residual model** (separate track, clearly labelled "market-aware"): offset = logit of the vig-free price as-of prediction time; small regularised correction from age, layoff and other candidates. Compare against the recalibrated market, not the raw market. | Test whether we add anything to the price. | −0.001 to −0.005 vs close, likely not significant; more room against the opener. |
| E10 | **Method and round model** (§7.2): competing-risks hazard, rescaled to the winner model. | Product features. | Beat "always decision" by 2–5 points; multi-class log loss below base rates. |
| E11 | **Prospective registry.** Timestamped, hash-committed predictions for every model version before every event, with the opening and closing lines recorded. | The only uncontaminated evidence, and the only valid way to evaluate LLM components. | Informative after 1,000+ fights (about two years). |
| E12 | **LLM-feature ablation**, prospective only (§6.3). | Test whether qualitative features add calibrated signal. | Null by default. |

### 8.2 Features ranked by expected value

Ranked for a stats-only model; "beyond market" marks those with evidence of under-pricing. [JUDGMENT, grounded in §3]

| Rank | Feature group | Evidence | Beyond market? |
|---|---|---|---|
| 1 | Age difference and age level; non-linear (penalty rising after about 34); age-by-division interaction | Strong, replicated, peer-reviewed support | Yes (+2.5 points) |
| 2 | Newcomer prior: pre-UFC record and opponent quality, feeder promotion, Contender Series route, pre-UFC rating | Only block to pass in mma-prediction; CageOracle leagues | Partly |
| 3 | Rating and strength of schedule: Elo or Glicko, average opponent rating, quality of wins and losses | Small consistent gain | No |
| 4 | Experience: UFC fights, UFC minutes, debut flags, five-round experience | Debut gap is the model's largest weakness | No |
| 5 | Striking differential: significant strikes landed minus absorbed per minute, accuracy, defence, knockdown rates; EB-shrunk | Core of every 0.63–0.65 model | No |
| 6 | Grappling: takedown rate, accuracy, defence, control-time share, submission attempts; EB-shrunk | Same | No |
| 7 | Durability: count of prior KO/TKO losses, recent KO loss, knockdowns absorbed | Strong for method of loss; neutral for winner | Method only |
| 8 | Layoff, non-linear, with a long-layoff flag | Raw effect real, mostly priced | No |
| 9 | Reach and height differences, interacted with heavier divisions | Small; heavyweight-specific | No |
| 10 | Opponent-adjusted rates and style interactions | Theoretically attractive; null in three projects | No |
| 11 | Stance matchup | Small and fading; stance label is a current snapshot | No |
| 12 | Short notice (especially ≤ 7 days), weight-class change, missed weight | Strong at ≤ 7 days but tiny n and 75% missing; availability-decay risk | Possibly at ≤ 7 days |
| 13 | Home country, travel distance, altitude | Weak; Brazil and travel are hypotheses | Possibly |
| 14 | Recent form, streaks, last-three averages | Null or negative in ablations | No |
| 15 | Scheduled rounds, cage size, referee, judges | For method and duration models only | n/a |
| — | Market-implied probability | Dominant, by an order of magnitude | Market-aware track only |

### 8.3 Leakage traps to test for

Each item should become an automated test or a documented audit.

**Feature-store leaks**

1. **Profile snapshot statistics.** ufcstats fighter pages show current career averages and record. Assert no feature reads from the fighter-profile table except immutable attributes. Datasets already in `data/external` are suspect: `kaggle_mdabbert_ultimate_ufc/ufc-master.csv` carries pre-aggregated averages reported to include future fights.
2. **Attribute missingness.** Height, reach, date of birth and stance are filled in more often for fighters with longer careers. *Blank-attribute test:* blank the whole fighters table; no feature other than those explicitly derived from immutable attributes may change. Add explicit missing-indicator analysis: if "reach is missing" predicts losing, that is a leak.
3. **Mutable attributes treated as static.** Stance (fighters switch), weight class (current, not at the time), nickname, team.
4. **As-of correctness.** *Mutation test:* alter the result and statistics of a later fight; every earlier feature row must be byte-identical, and the change must propagate forward.
5. **Same-event ordering.** State updates only after the whole event. Early UFC tournaments had fighters competing more than once per night.
6. **Global fits.** Scalers, imputation means, shrinkage priors, clustering (style archetypes), target encodings and feature selection must be fit on training rows only.
7. **Post-fight columns.** Method, round, time, bonuses, "details", and anything from the fight's own totals.
8. **Timing of pre-fight facts.** Referee and judges, missed weight, late replacements and catchweights are known only at certain times. Define prediction tiers (week-out, post-weigh-in, at close) and assert each feature's availability at its tier.
9. **Backfilled results.** Overturned results and revised statistics appear in today's scrape as if they were always so.
10. **Identity joins.** Name collisions, name changes and transliterations across ufcstats, odds and external sources. fightline-ml needed an alias table for 296 fights and still left 1.2% unjoined.

**Label and ordering leaks**

11. **Red corner or winner-first ordering.** Assert the positive-class rate is 50% ± noise after randomisation, and that the model's mean prediction for the listed-first fighter is 0.5. Check the raw data for the pre-2010 "red wins 99%" artefact.
12. **Both orientations in different folds** under swap augmentation.

**Evaluation leaks**

13. **Random or stratified splits**, including inside library defaults (cross-validated calibrators, early stopping, hyperparameter search).
14. **Tuning on the test window:** hyperparameters, early-stopping round, calibrator, blend weights, feature choice, bet filters. Any decision made after looking at final-window results invalidates that window.
15. **Odds timing.** "Closing" odds in public datasets are of mixed provenance; verify against a second source (fightline-ml found 97.4% agreement on the favourite and a median 5-point American-odds difference between two sets). A model that uses closing odds as a feature cannot be published before the close.
16. **Market comparison on different fights.** The model and the market must be scored on the identical set, with fights lacking odds reported separately.
17. **Survivorship in the fight list.** Cancelled bouts are absent; features such as "short notice" exist only for fights that happened.
18. **Feature availability decay** between training history and live inference.

**Sanity controls**

19. **Shuffled-label test:** AUC must be about 0.50 and log loss above 0.693. fightline-ml: 0.4992 ± 0.019.
20. **Implausibility alarm:** a stats-only model above about 68% accuracy, or within 0.01 log loss of the close on 1,000+ fights, triggers a leak audit before anything else.

**LLM-specific**

21. Pretraining knowledge of results; retrieval of pages edited after the fight; question sets that reveal the fight took place; echoing retrieved odds. Prospective evaluation only.

### 8.4 Realistic targets

| Tier | Accuracy | Log loss | Notes |
|---|---|---|---|
| Coin flip | 50% | 0.693 | |
| Red corner / younger fighter | 56–58% | — | |
| Rating only | 55–57% | 0.675–0.685 | |
| Reference LR (E4) | 61–64% | 0.640–0.650 | |
| **Target: best stats-only model** | **63–65.5%** | **0.630–0.640** | AUC 0.68–0.70 |
| Stretch: stats-only with pre-UFC priors and age curves | 65–66% | 0.620–0.630 | Roughly the opening line. Would be the best public result. |
| Opening line | ≈ 65.4% | ≈ 0.620 | |
| Closing line | 66.5–67% long run; 69–71% in 2023–2026 | 0.606 (2016–2026); 0.575–0.585 (2023–2026) | |
| Market-aware blend | ≈ market | 0.001–0.005 below the close | Needs thousands of fights to confirm |

Targets must be restated on our own evaluation window once E1 is done, because the market's score moves by 0.03 between eras. The honest product claim that this evidence supports is "a transparent, well-calibrated model that is close to the opening line and is tracked prospectively against the close", not "beats Vegas".

---

## 9. What I could not verify

- **Miller & Nichols (2026):** abstract only; sample size and effect sizes for youth and travel not seen.
- **Miller's UNR dissertation:** numbers taken second-hand from AgentMMA; the repository returned HTTP 403.
- **Gift (2018)** on judging favouritism and **Gift's 2015 cage-size analysis:** abstracts and secondary summaries only.
- **Yan et al. (ACM ICIIP 2024):** characterised only through a citing README.
- **Samuel et al. (2025)** LLM sentiment paper: the post-match-commentary concern comes from a search summary.
- **Elo parameter values for mma-prediction** come from a search summary, not the README.
- **Sherdog cage-size article:** found only on a Sherdog staging mirror; the canonical URL cited in §3.1 is inferred.
- **Author names** for the PLOS ONE stance paper (Baker & Schorer) and the LLM sentiment paper (Samuel et al.) are from memory or the file name, not confirmed on the page.
- **HEC Montréal thesis (Lam 2025)** and the **CMU capstone** on UFC betting could not be read.
- **Market accuracy by weight class:** no credible source exists; must be computed in E1.
- **Altitude and weight-class-change effects:** no credible quantitative source found.
- All **[PRAC]** numbers are self-reported by their authors. I did not run any of their code.
