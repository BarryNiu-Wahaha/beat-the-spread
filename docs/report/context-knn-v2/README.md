# Context KNN for NBA possession retrieval

[Engine](../../../scripts/simulation/context_knn.py) · [Selection lock](../../../data/metadata/context_knn_v2_lock.json) · [Reproduction and run history](../../handoffs/2026-12-15-context-knn-study.md) · [Free throws](#follow-up-on-free-throws-in-close-games) · [Turnovers](#follow-up-on-turnovers-and-transition-opportunities)

## Should the new engine replace the baseline?

**Keep it optional.** The new model predicted the next possession better than both references. That advantage narrowed by the end of the simulated game. Its mean distribution error fell 2.3% versus the conditional baseline, and was nearly identical to the earlier standardized KNN.

| Automatic engine | Mean CRPS ↓ | Margin MAE ↓ | Total MAE ↓ | Home win Brier ↓ | Next possession Brier ↓ |
| --- | ---: | ---: | ---: | ---: | ---: |
| Conditional baseline | 7.5831 | 9.358 | 11.919 | 0.2082 | 0.8944 |
| Standardized KNN, K=3 | 7.4119 | 9.429 | **11.310** | 0.2091 | 0.8915 |
| Context KNN, K=7 | **7.4083** | **9.298** | 11.352 | **0.2035** | **0.8841** |

The test covered **148 later games**, four quarter starts per game and three engines. At 500 paths each, the 1,776 forecasts used 888,000 paths. The primary score averages the distribution errors for final margin and total in points. The Brier scores measure probability errors. The next-possession score uses all positive-clock starts separately.

- **Versus conditional**, mean CRPS changed by −0.175 points (paired 95% interval −0.322 to −0.024). The improvement came mainly from the total. Its mean absolute error fell by 0.568 points.
- **Versus standardized KNN**, mean CRPS changed by −0.004 (−0.129 to +0.125). The next-possession Brier difference was clearer at −0.00742 (−0.00842 to −0.00642). Both home-win Brier comparisons spanned zero.
- **For a trader**, the closest historical possessions are a starting point for a scenario. These results measure the automated forecasts. An evaluation of human judgment would require adjustments recorded before the outcomes were known.

![Mean CRPS by quarter and home-win calibration on the 148 held-out games](holdout.png)

[Errors and coverage by quarter](by-quarter.csv) · [Aggregate metrics, calibration counts and intervals](summary.json)

## What changes at a possession start?

A turnover can create an opportunity to run. A made free throw usually leads to an inbound play. The possession table identifies both starts, but it does not confirm a fast break. Using the next possession's duration to classify it would leak the answer into the forecast.

The model uses one sampler with different historical neighbors for different starts. A previous made free throw is known. Whether the *new* possession includes a free throw is sampled jointly with points, duration and other event counts. A forecast during an awarded free throw would require additional state such as attempts remaining, shooter and retained-possession rules.

| Start | Validation possessions | Mean seconds | Median seconds | Mean points |
| --- | ---: | ---: | ---: | ---: |
| Defensive rebound | 13,341 | 11.18 | 10 | 1.17 |
| Turnover | 5,093 | 11.76 | 11 | 1.21 |
| Made free throw | 3,797 | 16.28 | 16 | 1.10 |
| Made field goal | 15,029 | 17.83 | 18 | 1.13 |
| Period start | 776 | 18.79 | 18 | 1.09 |
| Jump ball | 22 | 14.86 | 15 | 1.23 |

The nearest supported group matched the start type in all validation queries for the first five rows. **None of the 22 jump-ball starts had a matching nearest group.** The console flags queries with no matching start type. The [start-type diagnostics](starts.csv) describe historical associations.

## How the forecast works

1. **Freeze history.** The [loader](../../../scripts/simulation/context_data.py) reconciled counts against the warehouse audit. From 627,518 October 2019–December 2022 rows, it excluded 3,459 with reversed event IDs under the original training rule and 9,891 further rows ending at a period boundary. The remaining 614,168 rows from 3,158 games include complete games and retained segments of partial games. The recency weights were 1, 0.5, 0.25 and 0.02 for observations aged under one, two, three years or older at January 1, 2023.
2. **Find neighbors.** Group league possessions by phase (Q1–Q3, Q4 or overtime), clock band, offensive margin band and start type. Finer clock bands distinguish the final seconds. Retain 376 groups with weighted effective sample size (ESS) of at least 30. Distance equals squared clock-band difference plus half the squared margin-band difference, adding 4 for a phase mismatch and 9 for a start mismatch. Weight each of the K nearest groups by `ESS / (ESS + 100) / (1 + distance)^2` to limit the influence of large, distant groups.
3. **Account for the matchup.** Cross points (0, 1, 2, 3, 4+) with duration (0–6, 7–12, 13–18, 19–24, 25+ seconds) to get 25 outcomes. Shrink historical offense, defense and home/away frequencies toward league frequencies using 2,000 weighted observations of prior mass. Multiply normalized within-group weights by the profile-to-league frequency ratios. An unseen team receives a neutral factor. Distance penalties, shrinkage and age bands were fixed modeling choices. Only K and inclusion of the three optional profiles were selected on validation games.
4. **Simulate.** Apply any trader weights to the selected offense. Sample the group and a historical row, keeping its exact points, duration and event tags. A draw exceeding the remaining clock consumes the remaining time without adding points. The [path simulator](../../../scripts/simulation/emr_simulation_engine.py) advances through the remaining game, including overtime. Period-opening possession is simplified and future technical free throws are not modeled separately.

## Feature selection

The [selector](../../../scripts/simulation/select_context.py) scored all 38,058 positive-clock starts from 191 accepted games in January and February 2023. The objective was the multiclass Brier score for the next possession, summed across the 25 outcomes, averaged within each game and then across games. Analytic probabilities applied the same clock truncation as the simulator. Lower is better.

| K | Profiles | Validation Brier |
| ---: | --- | ---: |
| 7 | Home/away, offense, defense | 0.883920 |
| 7 | Offense, defense | 0.883927 |
| 7 | Home/away, offense | 0.884056 |
| 7 | Home/away, defense | 0.884518 |
| 7 | None | 0.884663 |
| 3 | Home/away, offense, defense | 0.884459 |
| 1 | Home/away, offense, defense | 0.885207 |

Removing offense produced the largest deterioration at K=7. Adding home/away to offense and defense changed Brier by only −0.000007, with a descriptive 95% interval spanning zero. The minimum-score rule retained all three profiles. The [24-way comparison](features.csv) includes paired game bootstrap intervals. Treat these intervals as exploratory because the same games determined the winner.

## Holdout design and limits

Commit `7c89de4` froze selection before scoring March 1 through April 9, 2023. The [six earlier study games](../../handoffs/2026-12-07-validation-run-ledger.md) were excluded. Both [reference implementations](../../../scripts/simulation/context_references.py) used the same history and date weights as the challenger. For comparability, no engine received the older matchup-specific team boost. These scores are a new controlled comparison, separate from the earlier EMR studies.

The first confirmed start of each regulation quarter supplied the score, offense and clock. Prior periods’ points include the separate technical free throw ledger. Reconciliation required unique quarter starts, period clock totals, audit counts, correct opening margins and correct final scores. One-step evaluation used the warehouse's offensive start margin. Final scores were used for reconciliation and scoring only.

Each engine produced 500 paths per start with a common seed by game and period. The samplers can consume different numbers of draws. The primary metric averages marginal continuous ranked probability scores (CRPS) for final margin and total. It scores both distributions in points and does not measure their dependence. Next-possession Brier has a different outcome space from home-win Brier. All forecasts used automatic settings without hindsight-assisted trader calls.

The [summary](summary.json) reports context minus reference with 5,000 paired game bootstrap draws. Negative differences favor context on error metrics. Games can share teams. Intervals omit model-selection and season-shift uncertainty and do not separately quantify Monte Carlo noise. This test covers one late-season window and excludes partial target games. Whether a human trader improves decisions remains open.

## Follow-up on free throws in close games

**Exploratory validation only.** After the holdout, I looked at one limitation of the frozen KNN. It assigns the same margin band to an offense leading by two, tied or trailing by two. If a trader expects a late foul, how much of that possibility should already be in the baseline?

[McFarlane’s endgame study](https://journals.sagepub.com/doi/10.3233/JSA-180231) examines time, score differential and the decision to foul. Our warehouse identifies possessions with offensive free throws. It cannot establish intent from that count. The [experimental sampler](../../../scripts/simulation/endgame_context.py) uses the sign of the offensive margin with 1–60 seconds left in Q4 or overtime and a gap of at most two points.

| Offense at start | Observed possessions with free throws | Frozen KNN | With margin sign |
| --- | ---: | ---: | ---: |
| Trailing by 1–2 | 5/44 (11.4%) | 28.7% | 18.0% |
| Tied | 2/28 (7.1%) | 34.4% | 20.5% |
| Leading by 1–2 | 36/68 (52.9%) | 35.4% | 50.0% |

The sampler learned from 2,370 training starts. It shrinks the recency-weighted free-throw rate for each group toward the pooled rate using 100 weighted starts as a prior. It divides the group odds by the pooled odds, then applies that ratio to historical rows containing an offensive free throw. Only the current simulated clock and score activate this rule. The trader's optional multiplier applies on top. A sampled row running past the buzzer contributes no free-throw event.

Across **140 validation starts in 43 games**, equal-game free-throw Brier fell from 0.2135 to 0.1601. The Brier score for the 25 points-and-time outcomes fell from 0.8461 to 0.8188. The tied group still substantially overpredicts free throws. Rates in the table average starts, while the scores give each game equal weight.

The same validation data suggested the feature and measured it. The [aggregate diagnostics](endgame-validation.json) include descriptive paired game intervals. The rule has no fresh holdout, full-game comparison or support for forecasts during a free-throw trip. It is separate from the model in Trader Console and all results in the chart above.

## Follow-up on turnovers and transition opportunities

[Cervone and colleagues](https://arxiv.org/abs/1408.0777) estimate within-possession value from optical tracking. [Sandholtz and Bornn](https://www.lukebornn.com/papers/sandholtz_aoas_2020.pdf) model transitions using shot clock and spatial state. The warehouse has period clock and previous event, with no comparable location or shot-clock series. A **steal credited on the turnover event** is observable when possession changes. It can signal an opportunity to run. The next possession's duration would leak the answer.

The [event join](../../../scripts/simulation/turnover_context.py) matched the game, period and event number against the original RDS extract. The code removed 21 identical copies from 89,219 training turnover events. It rejects conflicting duplicates, missing keys, clock mismatches and inconsistent team attribution. It recovered the team from a single-sided description on 3,303 training starts with no team ID. This preserved exactly one row for each of the 84,592 training starts after turnovers.

| Validation start | Count | Median seconds | Mean points | Frozen Brier | Split by steal credit |
| --- | ---: | ---: | ---: | ---: | ---: |
| Steal credited | 2,718 | 7 | 1.33 | 0.8746 | 0.8429 |
| No steal credited | 2,375 | 15 | 1.07 | 0.9061 | 0.8652 |
| All turnovers | 5,093 | 10 | 1.21 | 0.8897 | 0.8537 |
| Other starts | 32,965 | 15 | 1.14 | 0.8830 | 0.8830 |

The join matched all 5,098 validation starts after turnovers. Five had zero clock remaining and were excluded from scoring. The table shows start-level summaries and equal-game scores. A missing steal credit does not guarantee a dead-ball turnover. The sampler keeps the two groups separate where history supports them, using the same K=7 and matchup profiles.

**Combining both features.** In the [simulation test](../../../tests/test_turnover_context.py), a sampled turnover passes its steal label to the next simulated offense. The score flips from trailing by one to leading by one from the new offense’s perspective. The endgame sampler recomputes its free-throw adjustment from that state. It never requests a later observed event.

Over all 38,058 positive-clock validation starts, the joint Brier score was 0.88392 for the frozen model, 0.87910 with the turnover split, and 0.87901 with both changes. Most of the improvement came from the turnover feature. On the 140 close-game starts the combined score was 0.8121. The [recorded results](combined-validation.json) include coverage and paired game intervals.

These follow-ups reuse validation games. A new holdout should evaluate the combined engine over entire games and check feed availability at forecast time before enabling it in the replay. The frozen 148-game comparison above contains neither change.
