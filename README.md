# Game Outcome Simulation & Spread Analysis

**An NBA decision support platform for sportsbook traders.** Game Desk simulates possible final scores from the current game state, then compares a baseline with a trader's what-if scenario. It shows win probability, final-margin and total-point distributions, and the chance of covering a selected spread. Research & Review adds source-backed basketball research beside the simulation.

**Watch:** [2-minute overview](https://youtu.be/T-GDx4Bg4DA) · [10-minute product demo](https://youtu.be/AG9GakbZD-4)

> **Product direction:** Connect a live game API and refresh forecasts at confirmed possession starts. **Current demo:** Replay a historical game through those same decision points. Live feed integration is not implemented yet.

## The trading problem

A single predicted score cannot show the range of outcomes a trader needs to consider. If a team starts taking more threes, plays faster, or turns the ball over more often, the trader needs to see how that assumption changes the *distribution* of final margins and totals. Game Desk makes that comparison visible while keeping the trader in control of the assumption.

The simulation informs spread and total(over/under) analysis. It estimates win probability, but it does **not** calculate moneyline odds, set a sportsbook line, or publish a price. The demo's spread is hypothetical because the available historical odds data does not include matching spread or total lines.

## What the product does

1. **Monitor a game state.** Show score, clock, possession, and a baseline forecast at a confirmed possession start.
2. **Test an assumption.** Adjust tendencies toward 3PT attempts, 2PT attempts, turnovers, or free throws, along with pace, for a selected team and horizon. These controls shift relative sampling weights: 1× keeps the baseline tendency, while higher or lower values favor the event more or less. They do not specify target event frequencies.
3. **Compare outcomes.** Run baseline and scenario simulations from the same state and compare win chance, expected margin, final total, spread coverage, and both outcome distributions.
4. **Review evidence.** Search research documents, inspect their sources, and generate a cited answer in Research & Review. Evidence supports a human decision; the scenario is not presented as a causal effect.

## Two ways to simulate the next possession

1. **Conditional filtering (Game Desk).** At each possession start, the engine looks for historical possessions matching the offensive team, period, time range, score-margin range, and possession start type. If the matching group has too little historical support, the engine uses a broader group. It samples one outcome, updates the score and clock, and repeats until the game ends.
2. **K-nearest neighbors (KNN).** At each simulated possession, the engine finds nearby historical state groups for the same offensive team and period. The standardized model measures differences in time remaining and score margin using pregame historical standard deviations and applies a penalty for a different start type. It selects a group by similarity and historical weight, then samples one possession outcome from that group. Trader adjustments can change the sampling weights. Each path advances possession by possession to a final score.

### Final validation and held-out test

Both stages used **standardized KNN**. On five validation games with ten decision points each, we compared neighbor counts and trader-weight multipliers. At each point, 1,000 simulated paths produced a distribution of final scores. We compared the **mean simulated final total** with the actual final total and selected the configuration with the lowest mean absolute error (MAE).

The selected configuration, **K = 3 and a 1.2× trader multiplier**, was locked before testing on a sixth game, Orlando at Miami. Across its ten decision points, total-score MAE was **19.22 points for automatic KNN** and **18.67 with simulated trader input**. Final-margin MAE was 10.96 and 10.97 points, respectively. The experiment assumed eight of ten joint trader calls followed the hindsight direction. [Validation protocol and run ledger](docs/handoffs/2026-12-07-validation-run-ledger.md)

## Engineering highlights

| Area | Implemented work and evidence |
| --- | --- |
| **Large-scale ETL and data quality** | Extracted NBA play-by-play from SQLite through MySQL/RDS; used EMR Spark and HDFS to reconstruct possessions and publish an audited, Parquet-based S3 warehouse. **12.47 million** regular-season events produced **4.82 million** retained possession rows. A 100-game batch passed row-level reference comparison. |
| **Simulation service** | Built a conditional empirical outcome model from **4.73 million** eligible possessions. An EMR service samples complete remaining-game paths and returns baseline/scenario forecasts through an S3 request-response bridge. The demonstrated request returned **500 paths per side**. |
| **Full-stack application** | Built a compact two-view React/Vite interface and Python API for game monitoring, scenario controls, distributions, and research. Earlier Streamlit dashboards remain in the repository. |
| **RAG and document data** | Organized **2,100** source documents into **12,762** traceable passages; indexed BGE-M3 embeddings in local Qdrant and connected retrieval to cited OpenAI answers. MongoDB Atlas stores source documents. |
| **Operational data design** | Added a MySQL schema for replay sessions, checkpoints, scenario versions, and activations. The schema is available in code; persistence of UI actions is not yet integrated. |

## System design

```text
NBA play-by-play SQLite -> MySQL/RDS -> Parquet extract
  -> EMR Spark possession reconstruction + quality audit
  -> S3 fact/dimension warehouse -> conditional outcome model
  -> EMR baseline/scenario simulation -> S3 bridge -> Python API -> React Game Desk

Research documents -> MongoDB Atlas -> BGE-M3 embeddings -> Qdrant
  -> retrieval + cited answer -> Research & Review

Planned: live game API -> confirmed possession state -> the same forecast workflow
```

The warehouse separates possession facts from game, date, and team dimensions and keeps game-level audit and season-summary outputs. Each simulated path advances the score, clock, and possession until the game ends. Baseline and scenario use the same starting state and path budget, so the interface can show their differences directly.

**Technology:** Python, SQL/MySQL, Amazon RDS, PySpark, Amazon EMR, HDFS, S3/Parquet, MongoDB Atlas, Qdrant, BGE-M3, OpenAI API, React, Vite, and Streamlit.

## Explore the implementation

- [Data ingestion and RDS migration](scripts/data_ingestion/) · [Spark warehouse ETL](scripts/warehouse/) · [Simulation model](scripts/simulation/)
- [EMR monitor and Python API](scripts/game_monitor/) · [React application](web/game-desk/) · [RAG pipeline](scripts/RAG/)
- [Trader operational schema](scripts/create_trader_ops_core_tables.sql) · [warehouse validation record](docs/handoffs/2026-11-29-full-regular-season-warehouse.md)

## Demo and reproducibility

The current application runs locally against private AWS resources; there is no public production URL. The historical replay demonstrates the workflow, not live-feed readiness. Forecast probabilities are not calibrated as sportsbook prices, and the full replay-at-live-pace target has not been verified.

For setup from the original NBA SQLite file through a new RDS instance, S3 bucket, EMR cluster, model, and local application, see the separate [course reproduction README](https://github.com/BarryNiu-Wahaha/beat-the-spread/blob/submission/course-zip-instructions/README.md). Raw SQLite and research data are excluded from GitHub and must be supplied separately. The [Game Desk runbook](docs/handoffs/2026-12-03-game-desk-react-ui.md) covers the tested local startup sequence.
