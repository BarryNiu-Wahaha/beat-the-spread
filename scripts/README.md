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

Historical warehouse extraction, reconstruction, and validation.

- `build_mysql_pilot_warehouse.sql`: build the single-game MySQL warehouse pilot.
- `extract_regular_season_data.py`: extract regular-season RDS tables to season-partitioned Parquet input.
- `possession_reconstruction.py`: shared Spark possession-reconstruction and audit rules.
- `run_emr_regular_season_warehouse.py`: build and verify the full regular-season warehouse on EMR.
- `run_emr_pilot_warehouse.py`: build and verify the single-game EMR pilot.
- `pilot_possession_query.sql`: Spark SQL used by the single-game pilot.

## `simulation/`

Model preparation and complete-game path simulation using the existing S3 possession warehouse.

- `game_simulation.py`: SimPy mock feed and local conditional Monte Carlo remaining-game engine.
- `build_emr_simulation_model.py`: Spark preparation into a versioned, weighted outcome pool; no 100,000-row reservoir or precomputed forecasts.
- `emr_simulation_engine.py`: independent complete-game path simulation and Spark partition execution.

## `game_monitor/`

Single-game replay, forecast service and client, Streamlit dashboard, and timing trial.

The React Game Desk is in `web/game-desk/`; `web_api.py` serves its production build and a localhost Python API. It reuses the accepted 223-possession replay, the existing EMR S3 Bridge, and the Research & Review retrieval code. Build and start it from the repository root:

```powershell
npm --prefix web/game-desk install
npm --prefix web/game-desk run build
& 'D:/Miniconda3/envs/msba/python.exe' scripts/game_monitor/web_api.py --port 8600 --aws-profile 699092321599_msba-699092321599-student-role
```

Open `http://127.0.0.1:8600`. After replacing an EMR cluster, run `run_emr_monitor.py` first to verify the new Step and update `.local/emr-monitor-replay/bridge.txt`, then restart `web_api.py` so it reads that Bridge. A frontend edit only needs another build and browser refresh. An API edit needs an API process restart. `npm --prefix web/game-desk run test:browser` checks that both top-level views fit 1366×768 and 1280×720 without page scrolling; set `LIVE_FORECAST=1` to require a real 500-path EMR result at the first viewport. Research search reads the local corpus and Qdrant index; answer generation requires `OPENAI_API_KEY`, and opening full documents requires Atlas access.

- `prepare_game_monitor.py`: validate the single replay game. `--replay-only` saves only game/replay state for EMR mode; the legacy default also prepares local samples and cached baselines.
- `emr_monitor_service.py` / `emr_monitor_client.py`: private, possession-triggered request service and dashboard client. Newer states supersede older results.
- `measure_emr_monitor_pace.py`: later replay-trial script; sends one real request per confirmed start at 1x game-clock pace and records whether at least 178 of 222 evaluable starts finish before the next start.
- `game_dashboard.py`: Streamlit app. EMR mode combines monitoring, Trader controls, and distribution curves on one page; legacy mode retains its separate pages.
- `demo_game_scenario.json`: example Trader scenario for the pace trial.
- `run_emr_monitor.py`: on an existing EMR cluster, verify the saved model and auto-termination policy, upload this checkout's service and engine to an immutable source-hash S3 prefix, submit one service Step, and verify a real 500+500 forecast. It scans all active Step pages to avoid duplicates. `--check-existing` reuses the saved Step/Bridge without another submission; `--launch-dashboard` starts Streamlit after the smoke check.
- `forecast_request.py`: shared request construction for the Streamlit and React frontends.
- `web_api.py`: localhost API and static server for the React Game Desk and Research & Review views.

For a manually created cluster that is `WAITING`, run from this branch's repository root:

```powershell
& 'D:/Miniconda3/envs/msba/python.exe' scripts/game_monitor/run_emr_monitor.py --cluster-id j-REPLACE --aws-profile 699092321599_msba-699092321599-student-role
```

The command records `.local/emr-monitor-replay/session.json` and `bridge.txt`; it refuses a terminated cluster or an already active monitor Step. To recheck the same running service, add `--check-existing`. To launch the local page after that check, add `--launch-dashboard --port 8505` (or use another free port). The script never creates or terminates a cluster. See the [automation handoff](../docs/handoffs/2026-12-03-emr-monitor-automation-and-retest.md) for the live branch test and timing limits.

The single-game model was prepared on cluster `j-0216127XF1HMCQ1D7IU` on 2026-12-03 from the existing S3 warehouse at `s3://draftkings-datalake/nba-sim/warehouse/regular-season/regular-20261129-mx2nzjyg`. Its manifest records 4,732,898 eligible pregame possessions, including accepted and retained partial games, with no 100,000-row cap. The model is at `s3://draftkings-datalake/nba-sim/simulation/models/0022201224/emr_conditional_v1-20261203`. The cluster has only private IP addresses, so the local dashboard uses an IAM-protected S3 request/response prefix. The service keeps the filtered runtime model in memory and Spark executors simulate the paths. The 10,000-per-side trial took 106.8 seconds of computation from the opening state; the full 1x replay gate remains unmeasured. Use the [EMR restart runbook](../docs/handoffs/2026-12-03-emr-monitor-restart-runbook.md) after cluster termination; the [pilot handoff](../docs/handoffs/2026-12-03-emr-online-monitor-live-pilot.md) preserves the measured results.

The runtime engine now falls back to broader state groups when a narrow group's **weighted effective sample size** is below 30, even if the raw row count exceeds 30. This uses the saved model without rebuilding it. The current service Step and Bridge for this rule are in the [automation handoff](../docs/handoffs/2026-12-03-emr-monitor-automation-and-retest.md).

The old cluster was terminated after the pilot. To restart, follow the runbook's PowerShell steps in order: create a replacement EMR cluster, submit the Spark service through `aws emr add-steps` from the local workstation, regenerate `.local/emr-monitor-replay/` from S3, set the **new** S3 bridge address, and start local Streamlit on port 8504. The private EMR node cannot be reached by running `spark-submit` on this laptop.

The S3 bridge uses AWS IAM credentials rather than an API token. The HTTP mode still listens on `127.0.0.1:8765` by default and requires `GAME_MONITOR_API_TOKEN`. `GAME_MONITOR_SERVICE_URL` selects EMR mode. The dashboard does not substitute its legacy cache when the service is unavailable. The full 178/222 replay-start acceptance gate remains unmeasured.

To inspect the combined page layout now using the existing local game cache, run the following in PowerShell from the repository root. The banner labels all curves as UI samples; this mode does not contact EMR or run simulations.

```powershell
$env:GAME_MONITOR_PREVIEW = '1'
python -m streamlit run scripts/game_monitor/game_dashboard.py
```

After the service is available, a fresh full 1x timing trial can be run with a saved Trader scenario JSON (team, five weights, horizon, and hypothetical spread). It takes roughly one game-clock-length replay. The earlier trial was stopped for manual demo at 52/59 on-time starts, so the full 178/222 gate remains unmeasured:

```powershell
python scripts/game_monitor/measure_emr_monitor_pace.py --scenario-file scripts/game_monitor/demo_game_scenario.json --expected-paths 500 --output .local/emr-monitor-replay/pace-report.json
```

The report records each start's observed result, path counts and next-start deadline. The last start has no next-start deadline and is excluded from the 178/222 gate. If 500 fails, the measured 250-per-side budget is the next speed trial; it has greater Monte Carlo noise, so show its path count clearly.

Changing only the local Streamlit UI does not require rebuilding the S3 model or starting a new EMR cluster; restart the local Streamlit process to load the UI change. Changes to the service or simulation engine require uploading those changed scripts to a fresh versioned S3 jobs prefix and restarting the EMR service Step. Keep the S3 bridge session unique per new service run.

## `RAG/`

Research corpus chunking, vector indexing, retrieval, and the Research & Review Streamlit page.

- `build_parent_child_chunks.py`: build child retrieval windows linked to parent passages.
- `research_vector_index.py`: build and query the local Qdrant index.
- `research_dashboard.py`: run the Research & Review interface with `python -m streamlit run scripts/RAG/research_dashboard.py`.

Credentials must come from environment variables or hidden prompts. Do not place passwords, API keys, database URIs, or AWS credentials in these files.
