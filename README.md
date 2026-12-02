# DraftKings NBA Game Monitoring & What-if Simulation Platform

This project helps sportsbook traders explore how a change in offensive assumptions could affect an NBA game. The first release will replay historical games. At a confirmed possession start, a trader will be able to select a team, adjust its three-point attempt frequency, two-point attempt frequency, turnover rate, pace or free-throw frequency, and compare the scenario with the baseline. Both forecasts will show the final margin, total points, win probability and probability of covering a specified spread.

## Recent progress · 29 November 2026

The historical possession warehouse is available in S3. The team extracted 12,466,438 regular-season play-by-play events from RDS MySQL. Spark on Amazon EMR used HDFS for staging, reconstructed possessions by game and wrote season-partitioned Parquet to S3. The resulting `fact_possession/` table contains **4,820,532 possessions**. The [warehouse handoff](docs/handoffs/2026-11-29-full-regular-season-warehouse.md) gives the S3 path and table names.

| Outcome of the regular-season audit | Games |
| --- | ---: |
| All possessions retained | 9,603 |
| Usable possessions retained, uncertain segments excluded | 16,442 |
| Entire game excluded after quality checks | 1,346 |
| Play-by-play unavailable | 32,801 |
| **Total games audited** | **60,192** |

Play-by-play covers 26 seasons from 1996–97 through 2022–23, with 2012–13 missing and gaps within seasons. The S3 readback matched every game audit row and all 18,325 possessions in the 100-game reference batch. For a specific game, use `game_audit/` to check coverage and `excluded_segments/` to locate gaps. [Possession rule examples and validation](docs/handoffs/2026-11-29-possession-boundary-cases.md)

## What we are building next

The next step is to group retained possessions by the game state known at the start of each possession and build the baseline sampling distributions. The planned Monte Carlo engine will sample points and elapsed game time together, update the score, clock and possession, and repeat through the end of the game. Trader adjustments will change the sampling weights for the selected team while the scenario is active.

In parallel, a teammate is building the Trader operational database for scenario versions, effective periods, withdrawals and simulation runs. Once available, those records will feed the analytical warehouse alongside the historical game data. [Team responsibilities and integration plan](docs/handoffs/2026-11-28-parallel-historical-warehouse-and-oltp.md)

| Planned Streamlit page | What the trader will do |
| --- | --- |
| Game Monitoring | Follow the replay score, clock, possession and baseline forecast, then open a scenario at the selected point. |
| What-if Simulator | Adjust the five controls, compare outcomes with the baseline, and save or withdraw an adjustment. |
| Research & Review | Retrieve cited evidence with RAG and review the rationale and results of earlier adjustments. |

The current replay demo compares pace over one possession and saves the comparison in the session history. The remaining-game engine and its outputs are planned. The available odds snapshots contain moneylines only. The planned spread comparison will label a trader-supplied spread as hypothetical. [Product proposal](docs/proposal/DraftKings%20Project%20Proposal.docx) · [Project decisions](AGENTS.md) · [Data catalog](data/metadata/README.md)

## Run the Game Monitor and Simulator demo

From the repository root:

```bash
python -m pip install -r requirements.txt
python -m streamlit run scripts/monitor/game_monitor.py
```

Game Monitor reads the bundled [Lakers–Suns replay CSV](scripts/monitor/game_replay_0029600012.csv). Saving checkpoints or running the Simulator requires access to the team's MySQL RDS. Enter the project password in the app when prompted.

### Database setup

Use the team's existing RDS for the demo. For a fresh database setup, load the historical NBA source tables, then run [the MySQL warehouse script](scripts/warehouse/build_mysql_pilot_warehouse.sql) to populate `nba_sim_dw.fact_possession` for game `0029600012`. Next run [the trader operations core script](scripts/create_trader_ops_core_tables.sql) to create the session, checkpoint, scenario and version tables. See [the warehouse setup notes](docs/handoffs/2026-11-28-workbench-etl-pilot.md) for the source schema. [simulator_start.sql](scripts/monitor/simulator_start.sql) is an optional read-only check. Update its session and checkpoint filters to match the saved replay position.

### Demo walkthrough

1. In **Game Monitor**, advance to possession **57**, at **Q2 · 9:37**, with the Lakers leading **27–24** and on offense. Expand **Save replay progress**, enter the password and click **Save checkpoint**. Record the displayed session and checkpoint numbers. On the team's demo database, **Session 5 · Checkpoint 10** is already available at this point.
2. Open **Simulator**, enter the password, click **Load checkpoints** and choose that checkpoint. Set the relative weight for shorter possessions to **1.50** and click **Compare pace**.
3. Check the comparison against the **27** earlier Lakers possessions. Expected duration is **13.93 seconds** at baseline and **12.64 seconds** in the scenario. The expected Lakers lead after the possession is **4.00** and **4.01 points**, respectively.
4. Click **Save scenario** and look for the confirmation. Under **Saved scenarios**, select the saved scenario and version to view the full summary. On the team's demo database, **Scenario 4 · Version 1** is an existing example.

## Folder map

```text
README.md               Setup and working rules
requirements.txt        Python packages used by the current scripts
.env.example            Variable names only; no credentials
scripts/                Runnable project code grouped by responsibility
  data_ingestion/       Source inspection, collection and database loading
  warehouse/            MySQL/Spark warehouse extraction and reconstruction
  monitor/              Game Monitor, replay CSV and What-if Simulator
  RAG/                  Chunking, vector indexing and Research & Review UI
data/
  raw/                  Original NBA SQLite (and downloaded PDFs when available)
  staging/              Captured injury-report text and early news summaries
  collected/            Timestamped batches, raw responses, CSVs and audit logs
  metadata/             Dataset catalog, field dictionary, SQLite schema and checksums
docs/
  requirements/         Course requirements
  proposal/             Current Word proposal, including architecture
  planning/             Earlier supporting plans; may lag actual data
  handoffs/             Dated task and design handoffs; implementation status is explicit
tests/                  Offline tests for existing data pipelines
AGENTS.md               Maintained project decisions and progress evidence
```

Data batch names and paths are preserved so source links and resume commands continue to work. Files named `before_export_fix` and failed collection logs are audit history, not recommended analysis inputs. `data/metadata/dataset_catalog.csv` identifies these explicitly.

## Start locally

Clone the source repository and run commands from its root:

```powershell
git clone --branch trader-ops-sql https://github.com/BarryNiu-Wahaha/beat-the-spread.git
cd beat-the-spread
```

GitHub includes code, documentation, tests and `data/metadata/`. Raw datasets, collected responses, credentials and `release/` are excluded. Obtain data privately from the project owner and restore the documented paths before running scripts that read local data. GitHub does not host the 2.35 GB NBA SQLite database.

Use an existing Python environment, or create one. Run from this folder:

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
python -m unittest discover -s tests -v
python scripts/data_ingestion/look_at_nba_sqlite.py
```

`look_at_nba_sqlite.py` opens the original SQLite read-only and prints its tables, schemas and counts. It does not connect to RDS. The local data can be explored without credentials. These dependencies are not a lockfile; use the team's agreed environment for reproducible work.

## Data and metadata

Read [data/metadata/README.md](data/metadata/README.md) first. The catalog covers historical NBA tables, odds, Guardian articles, injury records, source text, mappings and collection audit files. It distinguishes observed sample dates from the intended three-year news window.

- One odds JSON element is one game at one collection time; expand bookmakers, markets and outcomes only when needed.
- Guardian articles are inside `payload.response.results` in the saved wrapper. `fields.bodyText` holds the body.
- Injury report text, original PDF files, article bodies and AI-written summaries are different evidence types. The current injury samples have text extracts, with no original PDFs downloaded.
- Keep game/player IDs as strings when loading CSVs or spreadsheets. Blank mappings mean unresolved, not zero.
- Historical NBA games end in 2023. Current 2026 odds/news cannot be forced onto historical game IDs.
- Build each forecast from information available at that replay state; final scores are evaluation outcomes. Keep entire games in chronological development/evaluation splits. Missing injury reports do not mean a player is healthy.

## Scripts

Run commands from the project root. The historical warehouse pipeline uses these entry points.

- [extract_regular_season_data.py](scripts/warehouse/extract_regular_season_data.py) extracts regular-season inputs and writes the source manifest.
- [run_emr_regular_season_warehouse.py](scripts/warehouse/run_emr_regular_season_warehouse.py) runs the Spark reconstruction, writes warehouse tables and checks them against the reference batch. It uses the [shared possession rules](scripts/warehouse/possession_reconstruction.py).

The following scripts support source inspection, migration and collection.

| Script in `scripts/data_ingestion/` | Purpose | External requests / writes |
| --- | --- | --- |
| `look_at_nba_sqlite.py` | Inspect historical SQLite tables and counts | Read-only local SQLite |
| `build_injury_news_sample.py` | Build injury CSVs, mappings and source metadata from saved text | Offline; overwrites the existing derived injury sample |
| `collect_odds_to_mongodb.py` | Collect one snapshot, or import saved JSON with `--import-file` | Default: one Odds request + Atlas write. Saved import: no Odds request. Add `--dry-run` for offline preview |
| `collect_guardian_to_mongodb.py` | Collect one page into Atlas, resume a saved batch, or run local monthly backfill | Default: one page + Atlas write. `--resume`: no API request. `--backfill`: local JSON/CSV only; add `--plan` for offline preview |
| `download_injury_pdfs.py` | Download the three already-discovered injury PDFs | NBA PDF requests; local writes |
| `collect_odds_sample.ps1` | Earlier single-request odds collector and CSV exporter | Odds API request; local writes |
| `migrate_sqlite_to_rds.py` | Copy SQLite into a new RDS MySQL database | Creates a database and copies rows; migration already completed, not an onboarding step |

Safe offline previews:

```powershell
python scripts/data_ingestion/collect_guardian_to_mongodb.py --backfill --plan
python scripts/data_ingestion/collect_odds_to_mongodb.py --import-file data/collected/odds_mongodb_20261118T021208Z_ccbe3ddf/odds_raw.json --dry-run
```

Each collector is now self-contained. The former standalone odds importer and Guardian local collector have been merged into these two files and removed.

When collection/import is intended, use the appropriate mode:

```powershell
# One new odds snapshot -> local backup + Atlas
python scripts/data_ingestion/collect_odds_to_mongodb.py

# Saved odds -> Atlas; no new Odds API request
python scripts/data_ingestion/collect_odds_to_mongodb.py --import-file data/collected/odds_mongodb_20261118T021208Z_ccbe3ddf/odds_raw.json

# One Guardian page (default: 10 articles with bodies) -> local backup + Atlas
python scripts/data_ingestion/collect_guardian_to_mongodb.py

# Saved Guardian MongoDB batch -> Atlas; no new Guardian request
python scripts/data_ingestion/collect_guardian_to_mongodb.py --resume data/collected/guardian_mongodb_20261118T025946Z_e999017a

# Explicit local backfill with a one-request budget; does not write Atlas
python scripts/data_ingestion/collect_guardian_to_mongodb.py --backfill --include-body --max-requests 1
```

Backfill retains the 2023-11-17 through 2026-11-17 date range and defaults to at most 100 requests per run unless overridden. Repeating the same backfill command reuses saved pages. `--resume` accepts a single-page MongoDB batch, not the monthly backfill directory.

Do not run every script as a setup checklist. Agree on collection budget before requesting more data. `--check-connection` on the Atlas collectors connects to Atlas and may create indexes.

## Configuration

`.env.example` lists the required variable names. The scripts read **process environment variables**, not `.env` files automatically. MongoDB collectors and importers prompt for a hidden URI if `MONGODB_URI` is unset. API collectors use `ODDS_API_KEY` or `GUARDIAN_API_KEY`; the monthly Guardian backfill requires its key in the environment. RDS scripts use `RDS_HOST` and `RDS_USER`, and prompt for the password.

Get credentials privately from the project owner. Do not put them in Python files, metadata, S3 handoff files or screenshots. The sharing package does not include AWS credentials or machine-specific editor settings.

## Sharing code and data

Share code through this GitHub repository. `.gitignore` excludes local data, credentials, environments, temporary files and the local release package. Markdown handoffs in docs/handoffs/ are included in Git. `.env.example` contains variable names only.

`release/draftkings-team/` is a separate local handoff package in the owner's workspace. Its `MANIFEST.csv` lists packaged files and SHA-256 hashes. It is not included in GitHub. Arrange access to the private datasets and S3 warehouse with the project owner. Metadata and checksums describe the collected snapshot, not files included in GitHub.

For implementation status and remaining work, use [AGENTS.md](AGENTS.md). This repository contains source code, documentation and metadata; it is not a deployed Streamlit/RAG application.
