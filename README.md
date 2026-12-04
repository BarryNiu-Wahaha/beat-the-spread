# Game Outcome Simulation & Spread Analysis

## Video walkthroughs

- [Two-minute project overview](https://youtu.be/T-GDx4Bg4DA)
- [Ten-minute demo](https://youtu.be/AG9GakbZD-4)

**NBA Game Desk is a replay-based decision support tool for sportsbook traders.** From the current score and clock, it simulates final-score distributions to estimate win probability, projected margin, and projected total. The market-facing analysis focuses on spread coverage and final-score totals; the app does not calculate moneyline odds. A trader can adjust five assumptions about future possessions and compare baseline and scenario outcomes. A separate research view retrieves source material and generates cited answers to support human judgment.

This is a replay-based decision support prototype. It does not ingest a live game feed, publish odds, or treat a scenario adjustment as a causal forecast.

## The problem and the product

During a game, traders need to see how an assumption changes the range of plausible outcomes, not just a single predicted score. **Game Desk** replays a historical NBA game from confirmed possession starts. It shows the game state, baseline forecast, five scenario controls (3PT frequency, 2PT frequency, turnover rate, pace, and free-throw frequency), and side-by-side distributions. It estimates win and spread-cover probabilities and shows a final-total distribution for over/under analysis. It does not derive or publish sportsbook lines. The spread shown in the demo is hypothetical because the available historical odds sample contains moneyline quotes, not matching historical spreads or totals.

**Research & Review** provides semantic retrieval over dated basketball documents, source expansion, and cited RAG answers. Evidence informs the trader's assumption; the simulation computes its effect.

## How it works

```text
NBA play-by-play SQLite
  -> MySQL on Amazon RDS
  -> Parquet extract
  -> EMR Spark: reconstruct and audit possessions
  -> S3: fact/dimension warehouse and conditional simulation model
  -> EMR: sample remaining-game paths for baseline and scenario
  -> S3 request/response bridge -> Python API -> React Game Desk

Research documents -> MongoDB Atlas -> BGE-M3 embeddings / Qdrant
                   -> retrieval + OpenAI cited answer -> Research & Review
```

The warehouse retains game, date, and team dimensions, possession facts, audit results, and season summaries. The simulator samples paired possession outcomes and durations from eligible historical states, advances score and clock, and repeats until each simulated game ends. Baseline and scenario runs start from the same observed game state and use the same path budget.

## Demonstrated scale and status

| Component | Evidence |
| --- | --- |
| Historical processing | 12,466,438 regular-season play-by-play events yielded 4,820,532 warehouse possessions; 100 games passed row-level comparison against a reference batch. |
| Simulation | 4,732,898 accepted or retained-partial possessions form the pregame model pool. A replay of game `0022201224` has 223 observed possessions; the current EMR monitor has produced 500 complete baseline paths and 500 scenario paths for a request. |
| Research | 2,100 source documents were split into 12,762 chunks and indexed as 12,762 local vectors; retrieval and cited answer generation were exercised end to end. |
| Application | Two-view React interface with a local Python API. Streamlit dashboards remain available as earlier interfaces. |

These counts describe recorded project runs, not a public hosted deployment. Forecast probabilities have not been calibrated as market prices. The target of finishing a full replay at live game pace remains unverified.

## Engineering work in this repository

- [Data ingestion](scripts/data_ingestion/) inspects and migrates the source SQLite database and collects odds and news documents for Atlas.
- [Warehouse ETL](scripts/warehouse/) extracts RDS data, reconstructs possessions in Spark, audits game quality, and writes Parquet fact and dimension tables to S3.
- [Simulation](scripts/simulation/) builds the conditional outcome model; [game monitor services](scripts/game_monitor/) submit EMR work, exchange requests through S3, and serve the local application.
- [Trader OLTP schema](scripts/create_trader_ops_core_tables.sql) defines replay sessions, checkpoints, scenario versions, and activations in MySQL. This schema is not yet connected to the UI.
- [RAG pipeline](scripts/RAG/) chunks research text, builds the local Qdrant vector index, retrieves evidence, and supports cited answers.
- [React frontend](web/game-desk/) presents the combined Game Desk and Research & Review views.

**Stack:** Python, SQL/MySQL on Amazon RDS, PySpark on EMR, HDFS, S3/Parquet, MongoDB Atlas, Qdrant, BGE-M3 embeddings, OpenAI API, React, Vite, and Streamlit.

## Run and reproduce

The application uses private AWS and database resources; there is no public production URL. For the full setup sequence starting with the local NBA SQLite file, including a teammate's own RDS, S3 bucket, EMR cluster, model, and local application, use the [course submission README](https://github.com/BarryNiu-Wahaha/beat-the-spread/blob/submission/course-zip-instructions/README.md). The raw SQLite database and collected research data are excluded from GitHub and must be supplied separately for a complete reproduction.

The current [Game Desk handoff](docs/handoffs/2026-12-03-game-desk-react-ui.md) documents the tested local startup flow. Historical validation details are in the [warehouse handoff](docs/handoffs/2026-11-29-full-regular-season-warehouse.md).
