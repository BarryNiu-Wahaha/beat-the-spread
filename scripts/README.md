# Script directory

Run commands from the repository root. Script names use `verb_object_scope` where practical; directories group code by responsibility.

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

Historical warehouse extraction, reconstruction, and validation.

- `build_mysql_pilot_warehouse.sql`: build the single-game MySQL warehouse pilot.
- `extract_regular_season_data.py`: extract regular-season RDS tables to season-partitioned Parquet input.
- `possession_reconstruction.py`: shared Spark possession-reconstruction and audit rules.
- `run_emr_regular_season_warehouse.py`: build and verify the full regular-season warehouse on EMR.
- `run_emr_pilot_warehouse.py`: build and verify the single-game EMR pilot.
- `pilot_possession_query.sql`: Spark SQL used by the single-game pilot.
- `prepare_game_monitor.py`: validate the single replay game. `--replay-only` saves only game/replay state for EMR mode; the legacy default also prepares local samples and cached baselines.
- `game_simulation.py`: SimPy mock feed and conditional Monte Carlo remaining-game engine.
- `build_emr_simulation_model.py`: Spark preparation from the existing S3 possession warehouse into a versioned, weighted outcome pool; no 100,000-row reservoir or precomputed forecasts.
- `emr_simulation_engine.py`: independent complete-game path simulation and Spark partition execution.
- `emr_monitor_service.py` / `emr_monitor_client.py`: private, possession-triggered request service and dashboard client. Newer states supersede older results.
- `measure_emr_monitor_pace.py`: later replay-trial script; sends one real request per confirmed start at 1x game-clock pace and records whether at least 178 of 222 evaluable starts finish before the next start.
- `game_dashboard.py`: Streamlit app. EMR mode combines monitoring, Trader controls, and distribution curves on one page; legacy mode retains its separate pages.

EMR mode is implemented in code but has not been run on the cluster. The following is the planned sequence, using an approved new model output prefix. Keep the driver endpoint private and provide `GAME_MONITOR_API_TOKEN` to both processes through their environments; do not put the token in a command or repository file.

```powershell
# On EMR: prepare the model once from the existing S3 warehouse.
spark-submit scripts/warehouse/build_emr_simulation_model.py --game-id 0022201224 --output s3://YOUR_BUCKET/YOUR_NEW_MODEL_PREFIX

# On EMR: start the long-lived service (10,000 paths per side by default).
spark-submit --py-files scripts/warehouse/emr_simulation_engine.py scripts/warehouse/emr_monitor_service.py --model s3://YOUR_BUCKET/YOUR_NEW_MODEL_PREFIX

# On the dashboard host: save only the observed replay, then set the private
# GAME_MONITOR_SERVICE_URL and the same GAME_MONITOR_API_TOKEN in the environment.
python scripts/warehouse/prepare_game_monitor.py --replay-only --destination .local/emr-monitor-replay
python -m streamlit run scripts/warehouse/game_dashboard.py
```

The service listens on `127.0.0.1:8765` by default. Use a private tunnel to the EMR driver, or run the dashboard on the same private host, and set `GAME_MONITOR_SERVICE_URL=http://127.0.0.1:8765` in that dashboard process. `GAME_MONITOR_SERVICE_URL` selects EMR mode. The dashboard does not silently substitute its legacy cache when the service is unavailable. The model builder and service still need cluster schema, memory, latency, and 178/222 replay-start acceptance tests before the new flow is considered validated.

To inspect the combined page layout now using the existing local game cache, run the following in PowerShell from the repository root. The banner labels all curves as UI samples; this mode does not contact EMR or run simulations.

```powershell
$env:GAME_MONITOR_PREVIEW = '1'
python -m streamlit run scripts/warehouse/game_dashboard.py
```

After the service is available, run a full 1x timing trial with a saved Trader scenario JSON (team, five weights, horizon, and hypothetical spread). This sends real 10,000-path requests and takes roughly one game-clock-length replay; it has **not** been run yet:

```powershell
python scripts/warehouse/measure_emr_monitor_pace.py --scenario-file .local/emr-monitor-replay/scenario.json --output .local/emr-monitor-replay/pace-report.json
```

The report records each start's observed result, path counts and next-start deadline. The last start has no next-start deadline and is excluded from the 178/222 gate. Only after a measured 10,000-path failure should the service and benchmark be rerun with `--paths-per-side 1000` and `--expected-paths 1000`, respectively.

## `RAG/`

Research corpus chunking, vector indexing, retrieval, and the Research & Review Streamlit page.

- `build_parent_child_chunks.py`: build child retrieval windows linked to parent passages.
- `research_vector_index.py`: build and query the local Qdrant index.
- `research_dashboard.py`: run the Research & Review interface with `python -m streamlit run scripts/RAG/research_dashboard.py`.

Credentials must come from environment variables or hidden prompts. Do not place passwords, API keys, database URIs, or AWS credentials in these files.
