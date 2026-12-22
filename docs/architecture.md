# Trader Console architecture

[Overview](../README.md) · [Warehouse schema](../scripts/warehouse/README.md) · [Replay setup](game-desk-demo.md) · [Recorded comparison](dashboard_previews/game-desk-replay.png)

A trader expects Dallas to take more threes. To isolate the effect of that judgment, Trader Console holds the game state, historical model and simulation budget constant while changing how it samples Dallas possessions. As play advances, the trader can see whether the assumption still matters.

The pilot combines **batch processing on AWS** with a **local replay application**. Spark prepares historical outcomes ahead of time. Each forecast simulates the rest of the game on demand.

```mermaid
flowchart TB
    subgraph Batch["Historical data preparation"]
        A["NBA SQLite"] --> B["MySQL on RDS"]
        B -->|Streaming extract| C["Season snapshots on S3"]
        C --> D["EMR Spark with HDFS staging"]
        D --> E["S3 Parquet warehouse and audits"]
        E -->|Earlier games| F["Versioned outcome pool on S3"]
    end
    subgraph Runtime["Single-game replay"]
        H["Local replay snapshot"] --> I["Python API"]
        J["React Trader Console"] <-->|Local HTTP| I
        I <-->|Requests and results| K["Private S3 session"]
        K <-->|Polling| L["EMR simulation service"]
    end
    E -->|Accepted target game| H
    F -->|Load and broadcast| L
```

## Two reads from the same warehouse

The [migration utility](../scripts/data_ingestion/migrate_sqlite_to_rds.py) copied the historical source to MySQL. The [extractor](../scripts/warehouse/extract_regular_season_data.py) streams rows, selects regular-season events and writes season-specific Parquet files plus a count manifest. The snapshot goes to S3. This separates a database read from repeatable Spark processing.

The [Spark driver](../scripts/warehouse/run_emr_regular_season_warehouse.py) groups events by season and game. Ordering matters within a game, while separate games can run in parallel. The [reconstructor](../scripts/warehouse/possession_reconstruction.py) tracks control of the ball and accounts for time and scoring in ambiguous stretches. The resulting facts preserve points and duration together, plus event counts and source boundaries. Separate audit and exclusion tables explain coverage.

| Consumer | Selection rule | Output |
| --- | --- | --- |
| [Replay preparation](../scripts/game_monitor/prepare_game_monitor.py) | Load the accepted target game. The pilot launcher expects 223 possessions. | A local game record, ordered possessions and manifest for replay |
| [Model preparation](../scripts/simulation/build_emr_simulation_model.py) | Select valid possessions from accepted and partial games strictly before the target date. | Weighted outcome pools and a versioned manifest for simulation |

The warehouse contained [4,820,532 retained possessions](handoffs/2026-11-29-full-regular-season-warehouse.md). The Dallas [model preparation run](handoffs/2026-12-03-emr-online-monitor-live-pilot.md) selected 4,732,898 eligible pregame possessions. These counts describe different stages. The forecast request contains the current state and omits future replay outcomes.

## One forecast, from the trader to Spark and back

1. **Capture the decision.** The [React client](../web/game-desk/src/App.jsx) submits a confirmed possession index and optional scenario. The [request builder](../scripts/game_monitor/forecast_request.py) includes the score, clock, offense, start type, model version, seed and hypothetical spread. A five-possession adjustment counts only the selected team’s possessions. The forecast still extends to the final score.
2. **Reach the private cluster.** The [launcher](../scripts/game_monitor/run_emr_monitor.py) assigns a fresh S3 prefix to the service session. The local client writes `requests/latest.json`. The [EMR service](../scripts/game_monitor/emr_monitor_service.py#L142-L180) polls it and publishes completed or failed results to `responses/latest.json`. This lets the laptop reach private EMR workers without an inbound web endpoint.
3. **Reuse history.** At startup the service collects the two teams’ specific pools plus general fallback groups and broadcasts them to Spark executors. This avoids a warehouse scan per adjustment. The filtered model must fit in driver and executor memory, a constraint to revisit before serving many games.
4. **Compare paths.** The [conditional Monte Carlo baseline](../scripts/simulation/emr_simulation_engine.py) broadens a historical match when baseline weighted effective sample size falls below 30. The scenario changes relative weights for three-point attempts, two-point attempts, turnovers, pace and free throws. Each draw advances the simulated score and clock. Spark partitions independent paths, then the engine summarizes margins, totals, wins and spread coverage.
5. **Reject stale results.** The [API](../scripts/game_monitor/web_api.py#L135-L148) checks request ID, state index, game ID and model version. A mismatch stays pending. The UI stops polling an obsolete request when the state changes. The latest-object design favors the current view and can supersede earlier requests. Concurrent traders would need isolated sessions or a queue with per-request results.

## Optional local context KNN

On the experiment branch, the [local forecast service](../scripts/game_monitor/context_forecast.py) uses the existing API and request coordinator. An explicit local option bypasses the S3 bridge. The same path simulator accepts a matchup-specific [context model](../scripts/simulation/context_knn.py) with a shared historical index and per-request weight caches. The original EMR route remains the default. The [model comparison](report/context-knn-v2/README.md) is an offline evaluation.

The [exporter](../scripts/simulation/context_artifact.py) verifies the training fingerprint and stores eligible sampling rows in Parquet, plus cell definitions, profile ratios, feature choice and a pool checksum in a JSON manifest. It leaves source event IDs, game IDs, dates and outcomes from the evaluation period out of the package. Use trusted copies of both files together. The checksum detects accidental pool changes, and does not authenticate the manifest.

## Calibration and blind decisions

The [V5 study](report/calibration-v5/README.md) separates two questions. How often does the final score fall within the forecast range? Does a decision made before the outcome improve that forecast? Each question has its own local serving path.

| Path | Inputs | Browser boundary | What persists |
| --- | --- | --- | --- |
| [Checkpoint replay](../scripts/game_monitor/calibration_forecast.py) | Prior-season history, pregame team factors, four confirmed starts and the frozen rank maps | The ordinary API exposes the four starts for navigation. The service recreates the original 500 paths per start and checks their digest. One response contains both raw and weighted distributions. | A private replay snapshot. Trader edits are exploratory and reset between starts. |
| [Blind replay](../scripts/game_monitor/blind_replay.py) | [First-half evidence](../scripts/simulation/blind_cases.py) and the raw Q3 forecast. Team profiles stop before April. | A separate loopback server exposes only the current anonymous prompt and a one-use decision ticket. No game API, outcome lookup or research endpoint is available. | [SQLite](../scripts/game_monitor/blind_decisions.py) stores confirmed decisions in order. Practice uses a temporary database. |

The blind evaluator checks completion, the decision chain, prompt fingerprints and regenerated baseline paths before reading final scores for that cohort. A participant with filesystem access could still inspect local files or rewrite the ledger. A multi-user study would need an independent custodian for outcomes, authenticated participants and durable append-only storage.

## Research and operational records

[Intelligence Hub](../scripts/RAG/) retrieves evidence from news and injury reports. The [indexing record](handoffs/2026-12-01-local-vector-index.md) covers 2,100 source versions and 12,762 passages. MongoDB Atlas stores documents, local Qdrant indexes BGE-M3 embeddings, and an optional OpenAI call generates cited answers. The trader decides which assumption to test. Research does not automatically set weights.

The [Trader Ops MySQL schema](../scripts/create_trader_ops_core_tables.sql) defines replay sessions, checkpoints, scenarios, versions and activations. [Integration stopped at the DDL](handoffs/2026-12-03-ui-main-and-trader-ops-oltp.md). The replay application does not persist trader decisions there.

## Operating limits and next steps

The [December EMR pilot](handoffs/2026-12-03-emr-online-monitor-live-pilot.md) recorded 106.8 seconds of computation for 10,000 paths per side at the opening state and 5.35 seconds for a warm 500-per-side request. The smaller budget trades precision for responsiveness. Neither time includes the full user experience. The [React pilot](handoffs/2026-12-03-game-desk-react-ui.md) displayed both distributions, but the full replay deadline target remains unverified. The service requires a running, billable cluster.

Before a live rollout, the next engineering steps would be to handle event corrections and duplicate deliveries from a live feed, persist scenario versions, and instrument end-to-end latency and stale responses. Calibration outside the four historical checkpoints and the value of real human input still need evaluation. The [earlier KNN experiment](handoffs/2026-12-07-validation-run-ledger.md) used hindsight-assisted assumptions and ran separately from Trader Console.
