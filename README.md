# NBA Play-by-Play Data Pipeline & What-If Simulator

Dallas has the ball against San Antonio. Suppose a sportsbook trader expects Dallas to take more threes. How much does that change its chance of winning by at least seven? 

My team built **Trader Console** to allow traders simulate the rest of the game from the same possession, once with the historical baseline and once with that assumption.(Taking more threes)

**Intelligence Hub** retrieves source passages from inqury report, news, post-game interview transcripts, using **RAG** to generate a grounded answer using simply human language. And use that to help you make a desicion in the **Trader Console**.

**Project overview.** A PySpark pipeline on Amazon EMR reconstructed **4.82 million audited possessions** from 12.47 million regular-season events stored in MySQL on Amazon RDS and wrote the results to Amazon S3 as Parquet. Our kNN model predicts how many points the offense will score and how many seconds will run off the game clock in the possession. It measures the distance from the current possession start to historical states using the period, time remaining, score margin and how the possession began. Then we update the state, possession by possession, until time runs off, and that's only one simulation. As we simulate the game for a large number of times, ideally 10,000 times(paths), we have a distribution of game outcomes(10,000 game outcomes), this Monte Carlo simulation gives you the forecast of final margin and total. Through a Python API, the React console shows how a change in shot selection or pace shifts the projected final score and the chance of covering a spread using Visualization tools.

[System architecture](docs/architecture.md) · [Spark job](scripts/warehouse/run_emr_regular_season_warehouse.py) · [Warehouse checks](scripts/warehouse/README.md) · [See the replay](#what-if-dallas-takes-more-threes) · [Try a trader decision without AWS](docs/game-desk-demo.md#blind-replay)

## [▶ Watch the 3-minute demo](https://youtu.be/AG9GakbZD-4)

[![Play the NBA Game Simulator demo on YouTube](docs/dashboard_previews/nba-demo.png)](https://youtu.be/AG9GakbZD-4)

**[Watch the 10-minute technical walkthrough](https://youtu.be/T-GDx4Bg4DA)**

Independent academic team project using DraftKings as a case study. The team has no official affiliation with DraftKings.

## How the pipeline works

Answering the Dallas question starts with a missed three. If Dallas gets the offensive rebound and scores two, the final possession is worth two points, yet it still contained a three-point attempt. To find possessions like this and simulate how much time they consume, we first had to turn individual shots, rebounds and fouls into ordered possessions.

```mermaid
flowchart LR
    A["MySQL on RDS"] -->|PyArrow| B["S3 event snapshots"]
    B --> C["PySpark on EMR"]
    C --> D["S3 possession warehouse"]
    C --> E["Game audits and exclusions"]
    D --> F["Pregame outcome pools"]
    E --> F
    F --> G["Simulation and replay"]
```

### 1. Keep each game in order while processing games in parallel

The [extractor](scripts/warehouse/extract_regular_season_data.py) streams MySQL rows and flushes Parquet batches of 16,384 events per season. It records counts in a manifest for Spark to check later. The [EMR job](scripts/warehouse/run_emr_regular_season_warehouse.py#L23-L59) groups game metadata and events by season and game ID. Each worker can reconstruct an entire game in sequence, and the job can rebuild one season independently.

### 2. Preserve reliable data when possession boundaries are unclear

In [Oklahoma City vs. San Antonio](docs/handoffs/2026-11-29-possession-boundary-cases.md), a missed putback and an offensive rebound share a timestamp. An early rule cleared the pending miss and skipped the next defensive rebound. That left the wrong team on offense.

The [reconstruction logic](scripts/warehouse/possession_reconstruction.py#L116-L222) marks an uncertain interval, records its points and duration, and resumes at a reliable boundary. The rest of the game can still contribute data if the clock, score and box totals reconcile. **Partial games supplied 2,987,411 retained possessions**, more than half the warehouse. Their audit status stays available to downstream users.

### 3. Check what actually landed in S3

The [full run](docs/handoffs/2026-11-29-full-regular-season-warehouse.md) audited 60,192 games, including those with no events. The [readback checks](scripts/warehouse/run_emr_regular_season_warehouse.py#L65-L88) compare season event totals with the extract manifest and each game’s fact count with its audit row.

| Scope | Recorded result |
| --- | --- |
| Source scan | 13,592,899 events scanned, 12,466,438 regular-season events selected |
| Warehouse | 4,820,532 possessions from 9,603 complete and 16,442 partial games |
| Games without facts | 32,801 missing play-by-play, 1,346 quarantined |
| 100-game reference | All audit rows and 18,325 possession rows matched in both directions, including duplicate counts |

## What if Dallas takes more threes?

Suppose a trader expects Dallas to favor three-point attempts. How much would that change the forecast probability of winning by seven or more?

The original recording and screenshot use the earlier view names, Game Desk and Research & Review.

![Recorded Trader Console comparison for San Antonio at Dallas with baseline and scenario distributions for home margin and total points](docs/dashboard_previews/game-desk-replay.png)

At tipoff on April 9, 2023, Dallas has the ball against San Antonio. In **Trader Console**, select Dallas for **Rest of game**, set **3PT attempt tendency** to **1.25×**, leave the other controls at 1× and choose **Run comparison**.

The engine gives extra weight to historical possessions containing a three-point attempt, including misses. The trader can check what the adjustment actually produced. In this example, 36.0% of sampled Dallas possessions contained a three-point attempt.

**In this replay, the estimated chance of winning by seven or more rose from 35.6% to 40.8%**, a change of 5.2 percentage points. That is the chance of covering a hypothetical −6.5 spread. The chance of winning by any margin was higher at 59.6% in the scenario. These estimates come from 500 paths per side and include sampling noise. The comparison measures sensitivity to an assumption and cannot establish a causal advantage.

### How the engine retrieves historical possessions

As the replay advances, the system recomputes the baseline at each confirmed possession start and reapplies the trader’s active weights to the new state. The trader can revise the assumption or limit it to the next five or ten team possessions. Each simulation still runs to the end of the game.

[Model preparation](scripts/simulation/build_emr_simulation_model.py) restricts history to dates before the replay game. Each method retrieves historical outcomes at every step of a Monte Carlo path. Each draw keeps points and elapsed time together and advances the simulated game.

| Retrieval method | How it selects the next possession |
| --- | --- |
| [Conditional baseline](scripts/simulation/emr_simulation_engine.py#L79-L106) · Trader Console demo | Match offense, period, clock range, margin range and start type. Progressively relax the match when the weighted effective sample size falls below 30. |
| [K-nearest neighbors](scripts/simulation/knn_state_model.py) · [Spark experiments](scripts/simulation/emr_trader_strength.py) | Find nearby historical state groups for the same offense and period. The standardized version scales clock and margin differences using pregame history and penalizes a different start type. Sample a group by similarity and historical weight, then draw an outcome from that group. |
| [Context KNN](scripts/simulation/context_knn.py) · [Optional local engine](docs/game-desk-demo.md#local-context-knn) | Retrieve similar league situations using finer late-clock bands and the previous event. Adjust the joint distribution of points and elapsed time using historical offense, opponent defense and home/away profiles. |

The [context KNN study](docs/report/context-knn-v2/README.md) selected one of 24 configurations on 191 validation games. On 148 later games, mean distribution error for margin and total fell 2.3% versus the conditional baseline and was nearly tied with standardized KNN. The new engine is optional. The recording shows the original conditional baseline.

A [follow-up on turnovers](docs/report/context-knn-v2/README.md#follow-up-on-turnovers-and-transition-opportunities) traces a feature from the event feed to the forecast. After a credited steal, the median possession lasted 7 seconds, compared with 15 after other turnovers. Matching on that distinction reduced prediction error for points and duration across 5,093 validation starts.

The [feature selection study](docs/report/possession-features-v3/README.md) built features for 947,534 possession starts on EMR and compared 33 candidates locally. Only a timeout during the previous possession passed both the cross-season and uncertainty checks. A [shooting audit](docs/report/possession-features-v3/README.md#how-much-did-the-shooters-change) raised a separate question. How long should yesterday’s team still influence today’s prediction?

In a [follow-up study](docs/report/roster-forecast-v4/README.md), we reconstructed on-court players from events known at each possession start and updated team profiles using completed games. Refreshing offense and defense lowered the average distribution error for final margin and total by **3.3% on 80 games from 2011–12** versus frozen profiles. A second 80-game check in late 2022 showed a 2.0% decrease. [Five more features](docs/report/roster-forecast-v4/feature-effects.png) helped forecast the next possession as a group. Their additional value for the final score remains uncertain. Both feature studies are offline experiments.

The [Python API](scripts/game_monitor/web_api.py#L135-L148) checks replies against the requested state so a late forecast cannot replace a newer one. The [React view](web/game-desk/src/App.jsx) shows both distributions and the achieved rates. The [EMR pilot](docs/handoffs/2026-12-03-emr-online-monitor-live-pilot.md) used 4,732,898 eligible pregame possessions. The [browser demonstration](docs/handoffs/2026-12-03-game-desk-react-ui.md) displayed 500 paths per side. Full-game latency at replay speed remains open.

### How reliable is the range a trader sees?

When the console gives an 80% range for the final total, a trader should expect roughly eight games in ten to finish inside it. We used earlier seasons to learn how much weight to give simulated finishes, then froze those weights before testing on 297 games from 2005–06. Across four checkpoints per game, the original 80% interval contained the final total **72.4%** of the time. Calibration widened the interval by **6.46 points** on average and brought coverage to **79.8%**. Home win probabilities showed no clear improvement. [Held-out results](docs/report/calibration-v5/README.md) · [Raw and calibrated forecasts in the console](docs/report/calibration-v5/trader-console.png)

The Dallas replay measures how much one assumption moves a forecast. Whether traders consistently improve forecasts remains an open question. An automatic halftime pace rule showed no clear benefit. We built a blind replay that records each decision before revealing results. At project close, human decision value remains unmeasured. [Blind replay guide](docs/game-desk-demo.md#blind-replay) · [Fictional practice example](docs/report/calibration-v5/practice.png)

### A question for future work

Could player ratings help the simulator adapt when a team's lineup changes? One possible extension is a **Kalman filter for player ratings**. It would carry forward each player's estimated contribution and its uncertainty, then update both as new game evidence arrives. A future study could compare forecasts using those ratings with the existing team profiles on fresh games.

## Explore further

- **Run or review the demo** with the [setup guide](docs/game-desk-demo.md), [script map](scripts/README.md) and [team presentation](Game%20Outcome%20Simulation%20%26%20Spread%20Analysis%20Deck.pdf). The EMR demo requires private AWS resources. The [local option](docs/game-desk-demo.md#local-context-knn) uses a private replay cache and model. There is no public production endpoint or live game feed.
- **Intelligence Hub** uses [document retrieval](scripts/RAG/) to show evidence for a trader’s judgment. The [indexing record](docs/handoffs/2026-12-01-local-vector-index.md) covers 12,762 passages. A teammate contributed the [Trader Ops schema](scripts/create_trader_ops_core_tables.sql). Saving UI actions to it remains planned.
- **Separate modeling experiment** — The [KNN study](docs/handoffs/2026-12-07-validation-run-ledger.md) selected a configuration on five games and evaluated it on one held-out game. Total-score MAE fell from 19.22 to 18.67 points while margin MAE rose from 10.96 to 10.97. The simulated trader used hindsight for direction. This study cannot establish real trader performance or validate the Trader Console baseline.
