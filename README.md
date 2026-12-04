# DraftKings NBA Game Monitoring & What-if Simulation Platform

This project replays a historical NBA game so a sportsbook trader can compare a baseline forecast with a five-control what-if scenario. Game Desk shows score, clock, final margin/total distributions, home win probability and coverage of a **hypothetical** spread. Research & Review retrieves dated news and injury-report evidence and can generate a cited answer. The app does not publish odds or use a live game feed.

## Architecture and current evidence

| Layer | Implementation | Status |
| --- | --- | --- |
| Historical source/RDBMS | NBA SQLite → existing RDS MySQL; `scripts/data_ingestion/` | One-time migration completed. Original SQLite is privately shared, not in GitHub. |
| Trader OLTP | `scripts/create_trader_ops_core_tables.sql` | MySQL 8 DDL for replay sessions, checkpoints, scenarios, versions and activations. The DDL has not been run as part of this Git integration; the UI does not yet persist Trader actions. |
| NoSQL | MongoDB Atlas; odds and Guardian collectors in `scripts/data_ingestion/` | Odds/news collectors are included. The larger research corpus is verified in Atlas, but its bulk import utility is not in this repository. |
| Big data/warehouse | `scripts/warehouse/`; RDS → Parquet → EMR Spark/HDFS → S3 | 12,466,438 regular-season events produced 4,820,532 possession rows. S3 has fact, dimension, audit and summary tables. |
| Simulator | `scripts/simulation/` and `scripts/game_monitor/` | A pregame model uses 4,732,898 eligible accepted/retained-partial possessions. The EMR service samples 500 complete remaining-game paths per side through an IAM-protected S3 Bridge. |
| RAG | `scripts/RAG/` | 2,100 versioned source documents and 12,762 chunks; local Qdrant holds 12,762 BGE-M3 vectors. OpenAI produces evidence-grounded answers. |
| Application | `web/game-desk/`, `scripts/game_monitor/web_api.py` | Current two-view React app and localhost Python API. Earlier Streamlit pages are retained. |

These are historical replay demonstrations. Forecast probabilities have not been calibrated as market prices. The full 1× replay latency target is not yet verified.

## Requirements and private configuration

Run commands from the repository root. The tested workstation uses Windows PowerShell, Python at `D:/Miniconda3/envs/msba/python.exe`, Node/npm, AWS CLI, and a MySQL client. Substitute your own Python path on another machine. EMR provides Spark/PySpark; the distributed job is not run on the laptop.

```powershell
python -m pip install -r requirements.txt
npm --prefix web/game-desk ci
```

For the optional one-time SQLite-to-RDS migration, also install `sqlalchemy` and `pymysql`. `.env.example` lists variable names only; scripts do **not** load it automatically. Set secrets privately in your shell/OS. Never commit keys, passwords or filled-in `.env` files.

| Private setting | Used for |
| --- | --- |
| AWS CLI profile with S3/EMR permissions | Warehouse/model access, Step submission and S3 Bridge |
| `RDS_HOST`, `RDS_USER`, hidden password prompt | One-time SQLite-to-RDS migration |
| MySQL login path | Read-only extraction from the existing `original_warehouse` database |
| `MONGODB_URI` | Atlas collectors and complete research-source expansion |
| `ODDS_API_KEY`, `GUARDIAN_API_KEY` | New external data collection only |
| `OPENAI_API_KEY` with `api.responses.write` | Optional RAG answer generation; retrieval works without it |

## Start the current app using the existing S3 model

Create or select an EMR cluster with Spark in `us-east-1`; wait for `WAITING` and keep it alive. For a **new** cluster ID, run the monitor command once from the repository root. Refresh AWS SSO first if the identity check fails.

```powershell
aws sts get-caller-identity --profile 699092321599_msba-699092321599-student-role --region us-east-1
& 'D:/Miniconda3/envs/msba/python.exe' scripts/game_monitor/run_emr_monitor.py --cluster-id j-REPLACE --aws-profile 699092321599_msba-699092321599-student-role
```

The script checks the cluster and saved model, uploads this checkout's service, submits one Step and requires a matching 500+500 forecast. It saves `.local/emr-monitor-replay/session.json` and `bridge.txt`. For the **same** running Step, add `--check-existing` rather than submitting another. The script never creates or terminates a cluster; EMR remains billable while running.

After the script finishes and returns the PowerShell prompt, start the local app:

```powershell
npm --prefix web/game-desk run build
& 'D:/Miniconda3/envs/msba/python.exe' scripts/game_monitor/web_api.py --port 8600 --aws-profile 699092321599_msba-699092321599-student-role
```

Open <http://127.0.0.1:8600> on this laptop. Keep that PowerShell window open and use another window for other commands. `Ctrl+C` stops the page. After changing cluster/Bridge, restart `web_api.py`: it reads `bridge.txt` only at startup. If port 8600 is occupied, inspect and stop the old `web_api.py` process before restarting; a configured-Bridge indicator alone does not prove the Step is live. See the tested [manual rerun guide](docs/handoffs/2026-12-03-game-desk-react-ui.md).

Optional Streamlit interfaces, each in a separate terminal:

```powershell
$env:GAME_MONITOR_SERVICE_URL = (Get-Content .local/emr-monitor-replay/bridge.txt -Raw).Trim()
python -m streamlit run scripts/game_monitor/game_dashboard.py --server.port 8505
python -m streamlit run scripts/RAG/research_dashboard.py --server.port 8501
```

The React Game Desk is the current combined monitor/simulator; Streamlit remains available for comparison.

## Rebuild or inspect each data system

These are **separate, intentional** workflows, not routine app-startup commands.

1. **Historical RDBMS:** Restore privately shared `data/raw/nba.sqlite`. Inspect it read-only with `python scripts/data_ingestion/look_at_nba_sqlite.py`. `scripts/data_ingestion/migrate_sqlite_to_rds.py` creates a **new** MySQL database on an existing RDS instance and copies tables/rows, but not indexes or keys. This migration already ran. `scripts/data_ingestion/explore_nba_source.sql` contains read-only source checks.
2. **Trader OLTP:** Review `scripts/create_trader_ops_core_tables.sql` in MySQL Workbench; run it against the intended MySQL 8 server when deploying. It creates `trader_ops` and five InnoDB tables. `CREATE TABLE IF NOT EXISTS` does not upgrade an existing populated schema, and the DDL does not insert scenario records.
3. **Atlas NoSQL:** The odds and Guardian collectors under `scripts/data_ingestion/` can create new snapshots or import saved batches into Atlas. Preview saved odds offline with `python scripts/data_ingestion/collect_odds_to_mongodb.py --import-file PATH_TO_ODDS_JSON --dry-run`. Real imports write Atlas; default collection modes also call external APIs. The [corpus handoff](docs/handoffs/2026-12-01-rag-corpus-and-chunking.md) documents the verified research collections. Recreating those full Atlas collections from a fresh clone is a current code gap.
4. **Warehouse ETL:** Configure a private MySQL login path for `original_warehouse`. Run `python scripts/warehouse/extract_regular_season_data.py --output PATH_TO_NEW_INPUT --login-path YOUR_LOGIN_PATH`. It writes `game.parquet`, `team.parquet`, season-partitioned `events.parquet` and `manifest.json`. Upload that new directory plus `run_emr_regular_season_warehouse.py` and `possession_reconstruction.py` to private S3 input/jobs prefixes. Submit the Spark driver on EMR with `--input S3_INPUT_PREFIX --output NEW_S3_OUTPUT_PREFIX --baseline S3_100_GAME_REFERENCE_PREFIX` (optional `--season`). It stages events on HDFS, writes S3 fact/dimension/audit/summary Parquet and verifies counts and the 100-game reference. The [warehouse handoff](docs/handoffs/2026-11-29-full-regular-season-warehouse.md) gives tested paths and counts.
5. **Simulation model:** `scripts/simulation/build_emr_simulation_model.py` runs with `spark-submit` on EMR against the S3 warehouse and writes the versioned conditional outcome pool. The existing tested model is reused by `run_emr_monitor.py`; rebuild only when changing its data or rules.
6. **RAG vectors:** Restore privately shared `data/collected/rag_chunks/chunks.jsonl`, then run `python scripts/RAG/research_vector_index.py build`. The first build downloads pinned public BGE-M3 INT8 ONNX weights to `.local/bge-m3-int8`; Qdrant persists under `.local/qdrant-research`. Full source expansion requires Atlas; answers require the OpenAI key. See the [RAG handoff](docs/handoffs/2026-12-01-local-vector-index.md).

For a warehouse rebuild, this is the AWS Step shape after filling in **new** input/output prefixes and an existing 100-game reference prefix. Run it only when intentionally rebuilding the warehouse; it writes S3 data and uses EMR compute:

```powershell
$Profile = '699092321599_msba-699092321599-student-role'
$ClusterId = 'j-REPLACE'
$Input = 's3://YOUR-BUCKET/nba-sim/input/NEW-RUN'
$Jobs = 's3://YOUR-BUCKET/nba-sim/jobs/NEW-RUN'
$Output = 's3://YOUR-BUCKET/nba-sim/warehouse/regular-season/NEW-RUN'
$Baseline = 's3://YOUR-BUCKET/nba-sim/warehouse/100-GAME-REFERENCE'
aws s3 sync PATH_TO_NEW_INPUT $Input --profile $Profile --region us-east-1
aws s3 cp scripts/warehouse/run_emr_regular_season_warehouse.py "$Jobs/run_emr_regular_season_warehouse.py" --profile $Profile --region us-east-1
aws s3 cp scripts/warehouse/possession_reconstruction.py "$Jobs/possession_reconstruction.py" --profile $Profile --region us-east-1
$Step = @{ Name = 'RegularSeasonWarehouse'; ActionOnFailure = 'CONTINUE'; HadoopJarStep = @{ Jar = 'command-runner.jar'; Args = @('spark-submit', '--py-files', "$Jobs/possession_reconstruction.py", "$Jobs/run_emr_regular_season_warehouse.py", '--input', $Input, '--output', $Output, '--baseline', $Baseline) } } | ConvertTo-Json -Depth 5 -Compress
aws emr add-steps --cluster-id $ClusterId --steps $Step --profile $Profile --region us-east-1
```

Wait for the Step to reach `COMPLETED`, then inspect `$Output/verified/`, `game_audit/` and `season_summary/` before using the new output. The placeholder S3 locations are not the tested production batch.

The tested S3 warehouse is `s3://draftkings-datalake/nba-sim/warehouse/regular-season/regular-20261129-mx2nzjyg/` (`fact_possession/`, `fact_technical_ft/`, `dim_game/`, `dim_date/`, `dim_team/`, `game_audit/`, `excluded_segments/`, `season_summary/`). The tested model is `s3://draftkings-datalake/nba-sim/simulation/models/0022201224/emr_conditional_v1-20261203/`. Use new output prefixes for rebuilds. Analytical SQL examples are in `scripts/warehouse/pilot_possession_query.sql` and `build_mysql_pilot_warehouse.sql`. OLTP-to-warehouse business ETL is still pending.

## Verification, submission and deployment limits

For offline checks, run `python -m unittest discover -s tests -v` and `npm --prefix web/game-desk run build`. Browser smoke requires installed Edge and a running API: `npm --prefix web/game-desk run test:browser`; set `LIVE_FORECAST=1` only when you intend to send real EMR requests. [scripts/README.md](scripts/README.md) maps each entry point.

GitHub includes source code, tests, docs, metadata and empty configuration examples. It excludes raw NBA SQLite, PDFs, collected JSON/CSV, research corpus exports, Qdrant/model caches, credentials and large S3 outputs. A course submission requiring **all code and data** therefore needs a separate private data ZIP/link or controlled S3/Atlas access in addition to this GitHub repository. The [data catalog](data/metadata/README.md) identifies local batches.

The current app is local React/Python backed by private EMR, S3, RDS and Atlas. A public production URL or completed EC2 deployment is not present in this repository. The full 1× replay latency gate and probability calibration remain unverified. [AGENTS.md](AGENTS.md) and dated [handoffs](docs/handoffs/) distinguish completed evidence from plans.
