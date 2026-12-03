# Script responsibilities and current paths (2026-12-03)

The user chose three sibling folders under `scripts/` so the historical warehouse ETL is separate from the simulation code and the single-game monitor. This is a local source reorganization; no RDS, S3, EMR, model, or data batch was changed.

| Folder | Responsibility | Files |
| --- | --- | --- |
| `scripts/warehouse/` | Extract regular-season data, reconstruct possessions, and write the S3 warehouse; retain the MySQL and EMR pilots | `extract_regular_season_data.py`, `possession_reconstruction.py`, `run_emr_regular_season_warehouse.py`, `run_emr_pilot_warehouse.py`, `build_mysql_pilot_warehouse.sql`, `pilot_possession_query.sql` |
| `scripts/simulation/` | Build the model from the S3 warehouse and simulate complete remaining-game paths | `build_emr_simulation_model.py`, `emr_simulation_engine.py`, `game_simulation.py` |
| `scripts/game_monitor/` | Prepare the replay, serve and request forecasts, display the Streamlit app, and measure 1x pace | `prepare_game_monitor.py`, `emr_monitor_service.py`, `emr_monitor_client.py`, `game_dashboard.py`, `measure_emr_monitor_pace.py`, `demo_game_scenario.json` |

Run local commands from the repository root. The [500-path restart runbook](2026-12-03-emr-monitor-restart-runbook.md) now uses `scripts/game_monitor/prepare_game_monitor.py` and `scripts/game_monitor/game_dashboard.py`. For a future EMR code upload, the service file comes from `scripts/game_monitor/`, while the engine and model builder come from `scripts/simulation/`. Existing S3 job objects retain their original basenames and were not uploaded or changed in this reorganization.

The Python imports, unit-test imports, dashboard test script paths, README commands, and current handoff commands were updated. `D:/Miniconda3/envs/msba/python.exe -m unittest discover -s tests -v` ran **67 tests: 66 passed and one Spark fixture skipped because Java is unavailable**. This is offline source-layout verification; it does not revalidate the terminated EMR service or finish the paused 178/222 deadline gate. Historical implementation plans under `docs/superpowers/plans/` retain their original file locations as records of work at the time.
