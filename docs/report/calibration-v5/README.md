# Can a trader trust the forecast range?

[Trader Console example](#a-trader-decision-at-halftime) · [Test scores](test.json) · [Results by checkpoint](by-checkpoint.csv) · [Run record](../../handoffs/2026-12-17-calibration-results-and-trader-replay.md)

When Trader Console shows an 80% interval for the final total, the actual total should land inside it about eight times in ten. The team-updated simulator covered **72.4%** of 1,188 forecasts across 297 held-out games. Reweighting the same paths increased coverage to **79.8%**. The average interval widened by 6.46 points. For the home margin, the original range was too wide and calibration narrowed it.

![Raw and calibrated coverage relative to the 50, 80 and 90 percent targets. All three margin intervals improved and two of three total intervals improved.](coverage.png)

## What improved and what remains uncertain

The primary score is the average of two continuous ranked probability scores (CRPS), one for margin and one for total. It compares each forecast distribution with the realized result. Lower is better. The mean fell **1.2%**. Home win Brier score and log loss both rose slightly, with intervals spanning zero.

| Held-out metric | Raw A | Calibrated B | B − A and paired 95% interval |
| --- | ---: | ---: | ---: |
| Mean CRPS, points | 6.2068 | 6.1319 | −0.0749 [−0.1422, −0.0090] |
| Mean absolute coverage gap, percentage points | 5.89 | 2.41 | −3.48 [−4.97, −1.02] |
| Margin CRPS | 4.8109 | 4.7725 | −0.0384 [−0.0651, −0.0082] |
| Total CRPS | 7.6028 | 7.4913 | −0.1115 [−0.2431, +0.0142] |
| Margin mean absolute error | 6.7075 | 6.6933 | −0.0142 [−0.0468, +0.0191] |
| Total mean absolute error | 10.4286 | 10.3612 | −0.0675 [−0.2379, +0.1073] |
| Home win Brier score | 0.167446 | 0.167893 | +0.000446 [−0.000579, +0.001489] |
| Home win log loss | 0.49294 | 0.49398 | +0.00104 [−0.00204, +0.00424] |

[Scoring](../../../scripts/simulation/calibration_scores.py) gives each game equal weight. The coverage gap averages the six absolute differences in the chart. The 5,000 paired bootstrap resamples keep all four forecasts of each game together. They describe uncertainty across games with the fitted model and simulated paths fixed. Repeated teams, the older NBA era and selection of complete games limit generalization. Checkpoint comparisons are descriptive.

| Confirmed possession start | Mean CRPS, A → B | Margin coverage at 80%, A → B | Total coverage at 80%, A → B |
| --- | ---: | ---: | ---: |
| Q1 opening | 8.280 → 8.174 | 89.6% → 85.9% | 70.7% → 81.1% |
| First Q2 start with 6 minutes or less | 6.846 → 6.722 | 87.9% → 83.8% | 73.7% → 80.5% |
| Q3 opening | 6.353 → 6.300 | 84.5% → 80.8% | 71.7% → 81.8% |
| First Q4 start with 3 minutes or less | 3.348 → 3.331 | 82.5% → 81.8% | 73.4% → 75.8% |

The mean width of the 80% margin interval fell from 24.85 to 21.99 points. The total interval grew from 27.09 to 33.55. Late Q4 totals still fell outside the range too often. The 50% interval for totals moved **farther** from its target, from 47.9% to 54.5%. There is no evidence here for applying these maps at arbitrary possession starts.

## How the comparison was kept chronological

1. The [input builder](../../../scripts/warehouse/prepare_calibration.py) reconciled the warehouse audit, event controls and possession sequence. The [development receipt](development-inputs.json) includes one excluded game with an unclassified foul. Each season used the preceding three seasons for league history, beginning with 2000–01 through 2002–03. The [V4 team update](../roster-forecast-v4/README.md) incorporates only earlier accepted games of the current season. The five extra possession features stayed out.
2. Fit on 304 games in 2003–04, then [compare eight maps and the unchanged baseline](candidates.csv) on 299 games in 2004–05. The [validation result](validation.json) favored separate asymmetric maps by checkpoint for both outcomes. Refit once on all 603 games and [freeze](../../../data/metadata/calibration_v5_lock.json) before scoring the 297 [test games](test-inputs.json) from November 2, 2005 through March 31, 2006. Reserve April for blind replay.
3. For each of the 500 paths per start, keep the simulated final margin and total together. [Calibration](../../../scripts/simulation/path_calibration.py) learns where actual results ranked among earlier simulations, shares tied ranks, and shrinks frequencies toward uniform using 100 games of prior weight. Multiply the two factors, bound the product to 0.25–4 and normalize. The average effective path count was 440, with a minimum of 392.
4. [Audit the scores](../../../scripts/simulation/verify_calibration.py) against an independent calculation that integrates squared CDF error across integer scores. The largest absolute discrepancy across checked CRPS and mean absolute error values was below 0.000000000001 point.

## A trader decision at halftime

Indiana leads Orlando 47–43. Suppose Orlando pushes the pace on its next ten possessions. In this [local replay](../../game-desk-demo.md#v5-checkpoint-replay), a 1.25× pace weight moves the calibrated mean total from **187.5 to 188.8**. The 80% interval shifts from **170–205 to 172–207**. The two distributions overlap substantially. This is one hypothetical decision, subject to simulation noise.

![Trader Console at Q3 opening with one temporary Orlando pace change, a baseline, an adjusted forecast and both 80 percent intervals.](trader-console.png)

### Does a weight change improve forecasts?

Each comparison needs the same starting state, simulation budget and path IDs. A and B are the unchanged forecasts. C uses the declared adjustment and D applies the frozen map to C. Compare **C with A** and **D with B** to isolate the decision. D versus A mixes two changes.

As a control, the [registered automated rule](../../../data/metadata/calibration_v5_protocol.json) compares the duration of the last ten home possessions before halftime with the preceding ten. A shift of at least two seconds changes the pace weight for ten future home possessions. The rule raised the pace weight in 123 games, lowered it in 67 and kept 107 unchanged across 297 games. It produced **no clear benefit**.

| Q3 opening only | Baseline CRPS | With rule | Change and paired 95% interval |
| --- | ---: | ---: | ---: |
| Raw, C versus A | 6.3531 | 6.3760 | +0.0228 [−0.0081, +0.0553] |
| Calibrated, D versus B | 6.3000 | 6.3235 | +0.0235 [−0.0076, +0.0559] |

The [automated results](automated.json) measure this one pace rule. **Human judgment remains unscored.** The [blind replay](../../game-desk-demo.md#blind-replay) records an explicit pass or a reasoned change before outcomes are available. Three pilot games and 37 separate study games have been prepared. No claim of trader skill, causal impact or profitability follows from these simulations.
