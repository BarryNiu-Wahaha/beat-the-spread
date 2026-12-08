# Five-game validation on the KNN branch

Branch `feature/knn-state-validation` was created from `feature/trader-validation-70` in the current workspace with its existing uncommitted changes. The 2.0× joint-control experiment was cancelled at the user's request. The EMR cluster was retained with idle termination disabled.

## Completed recent-history results before KNN

Five selected 2023 NBA games each contributed ten starts. All figures below use the same recent-history rule, 1,000 paths per forecast and equal weight per game. Eight of ten calls were assumed correct with hindsight. In a joint call all five non-tied directions are followed or reversed together. The twenty arrangements move the two incorrect calls within each game.

| Policy | Margin MAE | Total MAE | Home-win Brier | Hypothetical incremental gross profit |
| --- | ---: | ---: | ---: | ---: |
| Automatic | 9.561 | 22.131 | 0.16155 | Reference |
| One control, 1.5× | 9.527 | 22.156 | 0.16002 | +$3,136 |
| Five controls, 1.5× | 9.609 | 21.890 | 0.16081 | +$1,825 |

The joint-control gross result ranged from −$10,632 to +$8,891. At $250 assumed incremental cost, the mean net gain was $1,575 and scenario ROI was 630%. Each game was assigned $100,000 in new bets, split evenly between sides at generated moneyline prices, with unchanged volume. Actual sportsbook prices, flows, costs and trader decisions are unavailable.

Recent-history source run `20261207T225755Z-b32619bb` and joint run `20261207T232820Z-3e3612ab` have complete model/evidence or forecast/report artifacts. Earlier automatic retrieval using a three-year half-life yielded margin MAE 8.290 and total MAE 25.459. Reweighting recent history improved total MAE and worsened margin MAE.

## KNN validation protocol

The new Spark batch uses the same historical pools built strictly before each target date. At every simulated possession the executor retrieves up to three historical state buckets of the same offensive team and period, each with baseline effective sample size at least 30. Squared distance uses time-bin difference squared plus margin-bin difference squared plus four for a different start type. The effective historical sample mass of each neighbor is scaled by 1/(1+distance). With no eligible team/period bucket the existing hierarchy supplies a fallback.

Configuration is `data/metadata/trader_validation_knn.json`. The five control directions, incorrect-call placements and seed inputs are frozen from the previous experiment to isolate retrieval. This is a matched sensitivity check on five previously examined games. It measures retrieval over state buckets rather than whole-game similarity. The live Game Desk still uses its existing model.

EMR step `s-07212023NHOSL2MEVDM4`, run `20261207T234703Z-13c137aa`, is budgeted at 150,000 new paths. The cloud and local result prefix is the run ID under the existing trader-validation artifact roots.

This step completed and its 150,000 paths, 50 matched starts and frozen trader directions were verified. KNN automatic margin/total MAE was 9.634/20.147, versus 9.658/19.933 with five 1.5× controls. The hypothetical gross moneyline increment averaged −$3,237. See [five-game comparison](../report/2026-12-07-knn-trader-validation.html).

## Validation selection and locked test

The five development games select one of 1.0 (automatic), 1.2, 1.5 and 2.0 by minimum mean total-score absolute error. Exact ties favor the smaller multiplier. Secondary outcomes are margin MAE, Brier and the hypothetical moneyline ledger. Before computing the additional candidates, a sixth game was reserved by SHA256 ordering and replay integrity: Orlando at Miami, 2023-04-09, `0022201219`. It is disjoint from the five validation games and falls outside every history pool's strict pregame cutoff. The existing validation predictions were partly known when this protocol was specified.

The fixed split is stored in `data/metadata/knn_holdout_protocol.json`. The additional validation step is `s-00820252P5NEYL3UT53S`, run `20261208T000001Z-f35b0264`. A test configuration records the winner and all validation scores before starting the held-out game.

The user superseded the unstandardized test with a standardized grid before any holdout submission. The preceding grid finished on the five validation games only. Under unstandardized K=3 the validation total MAEs for weights 1.0/1.2/1.5/2.0 were 20.147/19.967/19.933/19.914. The original automated test submission was stopped and its holdout config was never written.

The replacement protocol is `data/metadata/standardized_knn_holdout_protocol.json`. It preserves the five validation games and Orlando–Miami holdout. The experiment fits the population SD of the two numerical state-bin features from strictly pregame possession counts, separately by offensive team and period. The squared z-score distance between bins cancels the centering means. For constant bins the scale is one. Team and period are categorical filters, and start type has a fixed categorical mismatch penalty. Validation uses K=3/5 and weights 1.0/1.2/1.5/2.0, selecting the lowest total MAE with smaller weight then K as tiebreakers. The one-game test uses the frozen winner and its automatic baseline. All trader calls remain hindsight-assisted scenarios.
