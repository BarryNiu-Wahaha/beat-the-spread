# Which possession features helped?

**One new feature passed.** A timeout recorded during the previous possession slightly improved the forecast for points and elapsed time on the next possession. The improvement did not carry through reliably to final margin and total. The strongest individual signal in the earlier work was a credited steal on the turnover that started the possession.

[Run handoff](../../handoffs/2026-12-15-context-knn-study.md#emr-possession-feature-etl-and-selection) · [Selection protocol](../../../data/metadata/possession_features_v3_protocol.json) · [Frozen choice](../../../data/metadata/possession_features_v3_lock.json) · [Historical test](summary.json) · [History audit](history.json)

## What was already in the model?

[Context KNN](../../../scripts/simulation/context_knn.py) matches seven groups of historical possessions across the league. Distance uses game phase (Q1–3, Q4, overtime), clock band, offensive margin band and start type. The model adjusts the distribution of points and duration for the offense, opponent defense and venue. It smooths each profile toward the league distribution with 2,000 units of prior weight.

- In the [earlier validation comparison](../context-knn-v2/features.csv), removing offense from K=7 increased Brier by 0.000598 and removing defense increased it by 0.000135. The change without venue was only 0.000007 and its interval included zero. This round held all three fixed.
- [Steal credit](../context-knn-v2/combined-validation.json) helps distinguish opportunities for transition after a turnover. On 5,093 such validation starts, Brier decreased by 0.036037. The label comes from the prior event. Inferring a fast break from the next possession's short duration would leak the answer.
- [Late-game foul tactics](../context-knn-v2/endgame-validation.json) motivated separate free-throw weights for the leading, tied and trailing offense. The rule applies within two points in the last minute of Q4 or overtime. The earlier 140-start sample is small. The v3 historical test evaluated the steal and late-game changes together, so it cannot isolate their individual gains.

## Which additions passed?

[The ETL](../../../scripts/warehouse/possession_features.py) builds seven team statistics over the previous 5, 10, 20 or all available games of the current season. It excludes the game being predicted, clears history at season boundaries and leaves 300 team-season openers without a prior rate. Rest differences, including back-to-backs, add one candidate. Four in-game features bring the total to 33.

[The selector](../../../scripts/simulation/select_features.py) scores the next possession across 25 outcomes. Five point categories (0, 1, 2, 3, 4+) are crossed with five elapsed-time bands split at 7, 13, 19 and 25 seconds. It accounts for the period clock, averages Brier within games and gives every game equal weight. A lower score is better.

Each validation season uses three prior seasons for training. We ranked [all 33 variants](single.csv) separately against the reference with steal and late-game adjustments. Then we tested the best variant in each family, adding it to any previously accepted features. This is a forward search, so interactions between rejected features remain untested.

The table shows **change in Brier multiplied by 1,000,000** for readability. Negative values favor the addition. The [full comparison](forward.csv) includes the unscaled values and 95% intervals from 5,000 paired resamples of games. A feature had to improve both seasons and have an interval entirely below zero. The first row compares against the reference. All later rows also include the timeout flag in their comparison model.

| Best variant in each family | 2016–17, 355 games | 2017–18, 552 games | Decision |
| --- | ---: | ---: | --- |
| Previous possession contained a timeout | −150.6 | −141.9 | **Keep** |
| Three-point attempt share, 5 games | −245.2 | +11.9 | Reversed in year two despite a favorable pooled result |
| Defensive team fouls, capped at four | −65.3 | −12.3 | Both improved, but the interval crossed zero |
| Defense in the penalty, estimated from fouls | −81.3 | +2.4 | Reversed |
| Offensive rating, 10 games | −73.8 | +20.9 | Reversed |
| Rest advantage and back-to-backs | −21.5 | +9.4 | Reversed |
| Offensive rebound share, 5 games | −64.8 | +52.1 | Reversed |
| Mean duration of 3–10 prior possessions this period | −46.3 | +47.0 | Reversed |
| Turnovers per 100 possessions, 5 games | −32.0 | +42.2 | Reversed |
| Average pace of both teams, 5 games | −231.6 | +184.5 | Reversed |
| Opponent defensive rating, 10 games | +45.6 | +5.0 | Worse in both |
| Free-throw attempts per field-goal attempt, 5 games | +25.7 | +45.9 | Worse in both |

The timeout flag uses event type 9 and actions 1, 2 or 7 within the preceding completed possession interval. A timeout logged after the current boundary cannot enter that start. [Simulated paths](../../../scripts/simulation/feature_model.py) carry forward the sampled timeout flag and clear it on a change of period. The signal does not identify who called the timeout or which play was drawn up.

## Did it help on a different season?

The [locked 2018–19 test](summary.json) trained on 238,888 rows from 1,254 accepted games in 2015–16 through 2017–18. On 137,651 starts in 683 games, the combined steal and late-game change reduced Brier from 0.881416 to 0.877408. Adding the timeout flag reduced it to **0.877236**. The incremental reduction was 0.000172, about 0.020% relative. The paired 95% interval for the change was −0.000205 to −0.000138.

A second comparison used 80 games selected by hashing game IDs, with 250 simulated paths per engine at each regulation quarter start. Adding the flag changed mean CRPS for final margin and total from 8.133 to 8.159 points. Lower is better. The paired difference was +0.026 points (95% interval −0.026 to +0.080). At these [quarter starts](../../../scripts/simulation/evaluate_features.py) the timeout flag always opens at zero. This comparison cannot isolate accuracy immediately after an observed timeout. The forecasts had no trader overrides. They cannot establish the value of human judgment.

## How quickly does team history go stale?

A turnover with a credited steal can indicate a transition opportunity across many teams. An old team scoring profile can describe players who have since left. **The current model discounts age but cannot detect a trade, an injury or a new rotation.** The league sample and the team profiles use the same age bands. The rolling candidates above reset each season, but none of those team rates made the final selection.

The [age audit](history.json) reads the actual Dallas replay pool. The [training snapshot](../../../scripts/simulation/feature_history.py) uses 2019–20 through December 2022. It freezes weights at January 1, 2023, which is 98 days before the April 9 replay. The model would miss any subsequent change to the team profiles.

| Age at cutoff | Weight per row | Eligible rows | Share of total initial weight |
| --- | ---: | ---: | ---: |
| Under 1 year | 1.00 | 117,619 | 55.30% |
| 1 to under 2 years | 0.50 | 157,161 | 36.94% |
| 2 to under 3 years | 0.25 | 61,693 | 7.25% |
| 3 years or more | 0.02 | 54,075 | 0.51% |

The thresholds use 365.25 days per year. Rows at least two years old contribute **7.76% of initial weight** across the entire eligible pool. A specific draw also depends on its seven matching groups, matchup and scenario. Its probability of selecting an old row can differ.

### How much did the shooters change?

For each field-goal attempt in 2022–23 before January 1, we checked whether that player had any recorded attempt **for the same team** in each earlier regular season. A player who moved from a different team counts as new to this team in this comparison. The percentages below are shares of attempts with no earlier match. They do not measure the percentage of players replaced.

| Earlier season | League, 86,682 attempts | Dallas, 2,666 | San Antonio, 3,052 |
| --- | ---: | ---: | ---: |
| 2021–22 | 23.8% | 18.9% | 20.2% |
| 2020–21 | 46.6% | 43.8% | 43.3% |
| 2019–20 | 62.3% | 47.4% | 75.5% |

[The audit](../../../scripts/simulation/audit_feature_history.py) uses the local SQLite source because the archived Spark event extract lacks shooter IDs. It reconciles made and missed field-goal events against both teams' box scores after removing duplicate event projections. It excludes games with conflicting keys, invalid shooters, unmatched teams or count discrepancies. It kept 492 of 546 games in 2022–23 through December and 3,064 of 3,369 in the three prior seasons. Allowing identified shots from excluded games in the **prior** lookup left every percentage unchanged. The source can still miss appearances. Attempts omit non-shooters, defensive roles and playing time. This is a descriptive check on the schedule, separate from the model's accepted-game sample. It uses no post-cutoff games or forecast scores.

### Next decision

Compare the frozen model with one that keeps a broad league history for rare situations and refreshes team profiles before each game. Compare current-season and trailing-game profiles with shrinkage toward the league when support is sparse. Measure continuity from prior games only, using previous shot or minute shares and confirmed pregame availability where timestamps exist. Use neutral values for missing availability. Reconstruct and reconcile substitutions before attributing effects to a five-player unit.

Choose intervals on development seasons and reserve a fresh evaluation period. Report changes by roster continuity and early versus late season, with game-level uncertainty for both next-possession Brier and final margin and total CRPS. Keep the 2018–19 and March–April 2023 results closed to tuning. A trader can already express an expected change in shot mix as a scenario. The historical evidence cannot determine the multiplier for a missing player.

## Reproduce from private inputs

The [handoff](../../handoffs/2026-12-15-context-knn-study.md#cloud-run-and-local-handoff) records the completed EMR step and S3 prefix. These commands describe the existing entry points from the repository root in the project's `msba` environment. The inputs and per-game files are private. Use a fresh output directory for reproduction. Reading the committed results requires no cluster or local data.

```powershell
$Warehouse = '.local/s3-backup/nba-sim/warehouse/regular-season/regular-20261129-mx2nzjyg'
$Events = '.local/s3-backup/nba-sim/input/regular-20261129-mx2nzjyg/events.parquet'
$Features = '.local/feature-study/features-20261215-a'
$Run = '.local/reproduce-v3'

python -m scripts.warehouse.verify_possession_features --warehouse $Warehouse --events $Events --directory $Features
python -m scripts.simulation.select_features --warehouse $Warehouse --features $Features --output "$Run/selection"
python -m scripts.simulation.evaluate_features --warehouse $Warehouse --features $Features --output "$Run/test" --workers 4
python -m scripts.simulation.feature_artifact --warehouse $Warehouse --features $Features --cache .local/context-replay --output "$Run/model"
python -m scripts.simulation.audit_feature_history --database data/raw/nba.sqlite --model "$Run/model" --output "$Run/history.json"
```

The verifier writes a local `readback.json`. Compare the new `selection.json` with the committed lock. The evaluator and exporter use the **committed** choice and ETL hashes. Preserve that lock. The existing output folders are `.local/feature-study/selection`, `test` and `artifact`. The latter contains the three files below. The exporter reloads and compares stored outcomes and cell support. Two local exports had matching SHA-256 digests.

| File | SHA-256 |
| --- | --- |
| `pool.parquet` | `b0efc931364d4aacb9b9eb650bb087f1d4f19dcec25695bb1a9a22bb013914fe` |
| `manifest.json` | `f186ff67265ba1b528976f9dd1a15e2154a7da39e8dbce91b57387ee5e9520a6` |
| `features.json` | `9462e7c4de0b6dba51f7e65ef45d49dd7b5658f25ed6d4763a3e53920a81a4c3` |

The deployment snapshot has 394,252 training rows in **2,019 games**, 390,548 eligible rows across 375 groups and 223 start records for game `0022201224`. Use [`feature_artifact.load_model`](../../../scripts/simulation/feature_artifact.py) with the matching replay. The [optional v2 launcher](../../game-desk-demo.md#local-context-knn) still expects its original artifact. No v3 UI or serving trial has run.
