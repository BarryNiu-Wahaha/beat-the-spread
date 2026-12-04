# UI merge and selected Trader Ops OLTP schema (2026-12-03)

The user requested the current React UI on `main` and only the operational database setup from `origin/trader-ops-sql`. Local `main` was fast-forwarded from `d9ccfa9` to UI commit `9fb73ef`; its file tree matches the UI branch at that point.

The Trader Ops branch adds two SQL files plus monitor/frontend files. Only `scripts/create_trader_ops_core_tables.sql` was selected. It creates the MySQL `trader_ops` schema and five InnoDB OLTP tables: `replay_session`, `session_checkpoint`, `scenario`, `scenario_version`, and `scenario_activation`. The source branch's one-off inspection queries and rolled-back demonstration transaction were removed so the selected file is an idempotent DDL script. The separate `create_trader_ops_simulation_tables.sql`, monitor files, CSV, frontend, README, requirements, and branch AGENTS changes were not imported. The simulation SQL depends on core tables and can be assessed separately later if needed.

No database was changed by this Git integration. Running the DDL on MySQL 8 requires an account with permission to create the `trader_ops` schema and tables. `CREATE TABLE IF NOT EXISTS` does not migrate an already existing table, so inspect `SHOW CREATE TABLE` before using it against a populated schema.

On merged `main`, the offline suite passed **80 tests, 1 skipped** because local Java is unavailable; the Vite production build and `git diff --check` passed. The DDL was inspected but was not executed against MySQL or RDS in this merge task.

The React [manual rerun guide](2026-12-03-game-desk-react-ui.md#manual-rerun-in-powershell) now selects `main`. Existing EMR and local page processes do not need to restart because this integration changes only Git branch state and adds the OLTP DDL.
