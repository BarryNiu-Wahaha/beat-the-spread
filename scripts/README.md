# Script directory

Run commands from the repository root. Script names use `verb_object_scope` where practical; directories group code by responsibility.

`create_trader_ops_core_tables.sql` is the selected MySQL 8 OLTP DDL from the Trader Ops branch. It creates the `trader_ops` schema plus replay session, checkpoint, scenario, version and activation tables. Review it before running against RDS; the Git merge does not execute it. See the [integration handoff](../docs/handoffs/2026-12-03-ui-main-and-trader-ops-oltp.md).

## `data_ingestion/`

Source inspection, API collection, MongoDB loading, injury-data preparation, and the completed SQLite-to-RDS migration utility.

- `look_at_nba_sqlite.py`: inspect the local NBA SQLite database read-only.
- `migrate_sqlite_to_rds.py`: create and populate the historical RDS database; retained for reproducibility, not routine setup.
- `collect_odds_to_mongodb.py`: collect or import odds snapshots.
- `collect_guardian_to_mongodb.py`: collect, resume, or backfill Guardian articles.
- `build_injury_news_sample.py`: build the derived injury-news sample.
- `download_injury_pdfs.py`: download the known injury-report PDFs.
- `explore_nba_source.sql`: read-only MySQL exploration queries.
- `collect_odds_sample.ps1`: legacy one-snapshot collection helper.

## `warehouse/`

The [warehouse guide](warehouse/README.md) traces a Dallas possession through the schema, exclusion rules and Spark readback checks.

- `build_mysql_pilot_warehouse.sql`: build the single-game MySQL warehouse pilot.
- `extract_regular_season_data.py`: extract regular-season RDS tables to season-partitioned Parquet input.
- `possession_reconstruction.py`: shared Spark possession-reconstruction and audit rules.
- `run_emr_regular_season_warehouse.py`: build and verify the full regular-season warehouse on EMR.
- `run_emr_pilot_warehouse.py`: build and verify the single-game EMR pilot.
- `pilot_possession_query.sql`: Spark SQL used by the single-game pilot.
- [run_possession_features.py](warehouse/run_possession_features.py) prepares the team totals and a finite [Spark step](warehouse/emr_possession_features.py). [possession_features.py](warehouse/possession_features.py) reconstructs pregame and possession-start features. [verify_possession_features.py](warehouse/verify_possession_features.py) checks the S3 readback against the local source.
- [export_rotation_events.py](warehouse/export_rotation_events.py) reads player events from SQLite. [build_rotation_history.py](warehouse/build_rotation_history.py) separates observable [lineups](warehouse/rotation_features.py) from completed-game totals. [prepare_roster_inputs.py](warehouse/prepare_roster_inputs.py) joins historical player shares to possession starts for the local v4 study.

## `simulation/`

Model preparation and complete-game path simulation using the existing S3 possession warehouse.

- `game_simulation.py`: SimPy mock feed and local conditional Monte Carlo remaining-game engine.
- `build_emr_simulation_model.py`: Spark preparation into a versioned, weighted outcome pool; no 100,000-row reservoir or precomputed forecasts.
- `emr_simulation_engine.py`: independent complete-game path simulation and Spark partition execution.
- [knn_state_model.py](simulation/knn_state_model.py) and [knn_holdout.py](simulation/knn_holdout.py) support the separate [validation study](../docs/handoffs/2026-12-07-validation-run-ledger.md). Trader Console serves the conditional baseline.
- [context_data.py](simulation/context_data.py) and [context_knn.py](simulation/context_knn.py) build the offline training snapshot and context-aware sampler. [select_context.py](simulation/select_context.py) locks the selection before [evaluate_context.py](simulation/evaluate_context.py) compares it with both references. See [results](../docs/report/context-knn-v2/README.md) and [local serving instructions](../docs/game-desk-demo.md#local-context-knn).
- [endgame_context.py](simulation/endgame_context.py) studies how leading, trailing or tying in the final minute changes free-throw frequency. The [follow-up](../docs/report/context-knn-v2/README.md#follow-up-on-free-throws-in-close-games) uses training and validation games only. The replay and frozen holdout model are unchanged.
- [turnover_context.py](simulation/turnover_context.py) joins possession boundaries to source events, checks team and clock agreement, and compares the [steal feature and combined sampler](../docs/report/context-knn-v2/README.md#follow-up-on-turnovers-and-transition-opportunities) on the same validation games.
- [feature_history.py](simulation/feature_history.py), [select_features.py](simulation/select_features.py) and [evaluate_features.py](simulation/evaluate_features.py) join the verified inputs, compare 33 candidates over two seasons and score the locked choice on a third. The [v3 report](../docs/report/possession-features-v3/README.md) explains the result.
- [feature_model.py](simulation/feature_model.py) simulates the selected research model. [feature_artifact.py](simulation/feature_artifact.py) exports its replay pool and [audit_feature_history.py](simulation/audit_feature_history.py) measures historical weights and changes in who took shots. The v3 files are separate from the v2 launcher.
- [roster_history.py](simulation/roster_history.py) updates team profiles before each game. [select_roster_features.py](simulation/select_roster_features.py) chooses features and [evaluate_roster.py](simulation/evaluate_roster.py) tests the [frozen sampler](simulation/roster_model.py) against v3 and the team update alone. See the [v4 results](../docs/report/roster-forecast-v4/README.md) and [reproduction steps](../docs/handoffs/2026-12-16-roster-feature-evaluation.md#reproduce-locally).

- [prepare_calibration.py](warehouse/prepare_calibration.py) builds chronological inputs. [calibration_replay.py](simulation/calibration_replay.py) creates paired final scores. [calibrate_forecasts.py](simulation/calibrate_forecasts.py) separates selection from testing. [verify_calibration.py](simulation/verify_calibration.py) checks the V5 results against the warehouse and a second scoring calculation. See the [study](../docs/report/calibration-v5/README.md) and [commands](../docs/handoffs/2026-12-17-calibration-results-and-trader-replay.md).
- [blind_cases.py](simulation/blind_cases.py) builds anonymous prompts from first-half evidence, verifies the stored paths offline and scores a cohort only after every decision is recorded.

## `game_monitor/`

Start with the [Trader Console setup guide](../docs/game-desk-demo.md) for the React build, private AWS prerequisites, monitor startup and API. The [December pilot](../docs/handoffs/2026-12-03-emr-online-monitor-live-pilot.md) and [React run record](../docs/handoffs/2026-12-03-game-desk-react-ui.md) document prior sessions.

- `prepare_game_monitor.py`: validate the single replay game. `--replay-only` saves only game/replay state for EMR mode; the legacy default also prepares local samples and cached baselines.
- `emr_monitor_service.py` / `emr_monitor_client.py`: private, possession-triggered request service and dashboard client. Newer states supersede older results.
- `measure_emr_monitor_pace.py`: later replay-trial script; sends one real request per confirmed start at 1x game-clock pace and records whether at least 178 of 222 evaluable starts finish before the next start.
- `game_dashboard.py`: Streamlit app. EMR mode combines monitoring, Trader controls, and distribution curves on one page; legacy mode retains its separate pages.
- `demo_game_scenario.json`: example Trader scenario for the pace trial.
- `run_emr_monitor.py`: on an existing EMR cluster, verify the saved model and auto-termination policy, upload this checkout's service and engine to an immutable source-hash S3 prefix, submit one service Step, and verify a real 500+500 forecast. It scans all active Step pages to avoid duplicates. `--check-existing` reuses the saved Step/Bridge without another submission; `--launch-dashboard` starts Streamlit after the smoke check.
- `forecast_request.py`: shared request construction for the Streamlit and React frontends.
- `web_api.py`: localhost API and static server for the React Trader Console and Intelligence Hub views.
- [calibration_forecast.py](game_monitor/calibration_forecast.py) runs the [four-checkpoint replay](../docs/game-desk-demo.md#v5-checkpoint-replay) with a frozen path calibration map. It bypasses the EMR bridge.
- [blind_replay.py](game_monitor/blind_replay.py) serves the [decision exercise](../docs/game-desk-demo.md#blind-replay) separately. Default practice uses fictional examples. An explicit cohort folder enables the private [decision log](game_monitor/blind_decisions.py).

### Earlier Streamlit interface

To inspect the combined page layout now using the existing local game cache, run the following in PowerShell from the repository root. The banner labels all curves as UI samples; this mode does not contact EMR or run simulations.

```powershell
$env:GAME_MONITOR_PREVIEW = '1'
python -m streamlit run scripts/game_monitor/game_dashboard.py
```

### Replay timing trial

For a future authorized trial, set `AWS_PROFILE` and `GAME_MONITOR_SERVICE_URL` in the trial shell to the active AWS profile and S3 bridge. This sends real forecast requests. The [demo scenario](game_monitor/demo_game_scenario.json) uses 1.2× for three-point attempts. The recorded React example uses 1.25×.

```powershell
python scripts/game_monitor/measure_emr_monitor_pace.py --scenario-file scripts/game_monitor/demo_game_scenario.json --expected-paths 500 --output .local/emr-monitor-replay/pace-report.json
```

The report records each start's observed result, path counts and next-start deadline. The last start has no next-start deadline and is excluded from the 178/222 gate. If 500 fails, the measured 250-per-side budget is the next speed trial; it has greater Monte Carlo noise, so show its path count clearly.

## `RAG/`

Research corpus chunking, vector indexing, retrieval, and the Intelligence Hub Streamlit page.

- `build_parent_child_chunks.py`: build child retrieval windows linked to parent passages.
- `research_vector_index.py`: build and query the local Qdrant index.
- `research_dashboard.py`: run the Intelligence Hub interface with `python -m streamlit run scripts/RAG/research_dashboard.py`.

Credentials must come from environment variables or hidden prompts. Do not place passwords, API keys, database URIs, or AWS credentials in these files.
