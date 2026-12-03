# DraftKings NBA Game Monitoring & What-if Simulation Platform

This project helps sportsbook traders explore how a change in offensive assumptions could affect an NBA game. The current demonstration replays one historical game. At a confirmed possession start, a trader can select a team, adjust its three-point attempt frequency, two-point attempt frequency, turnover rate, pace or free-throw frequency, and compare the scenario with the baseline. Both forecasts show final margin, total points, win probability and probability of covering a hypothetical spread.

## Single-game dashboard · 2 December 2026

The Game Monitoring and What-if Simulator pages now replay one verified S3 warehouse game: **San Antonio at Dallas, 9 April 2023** (`0022201224`). Its 223 ordered possessions reproduce the recorded final, **Spurs 138–Mavericks 117**. SimPy releases possessions as a mock API feed. Auto-play defaults to 1× recorded game-clock time: an 18-second possession arrives after 18 wall-clock seconds, with a countdown during the possession. Timeouts and period breaks are excluded as requested; the four quarters therefore play in 48 minutes. The monitor reads a cached experimental baseline at each confirmed possession start; the simulator runs 1,000 baseline and 1,000 adjusted remaining-game paths on request and charts their final margin and total distributions.

The first game candidate had a malformed event/clock boundary despite an `accepted` audit, so the demo uses the next recent game that also passes strict order and score checks. The preparation script reads the pinned S3 batch once. It excludes games on or after the replay date, filters invalid historical possession rows, and retains a reproducible 100,000-row reservoir from 1,826,131 eligible prior possessions. The ignored local cache is under `.local/game-monitor/`; the dashboard does not query S3 or launch EMR on each click. The baseline and weight effects are **experimental and uncalibrated**. This is a historical replay, not a live game API or production trading system. [Dashboard handoff](docs/handoffs/2026-12-02-game-monitor-simpy.md)

Each historical game receives a pregame demonstration weight: a three-year recency half-life (with a 0.1 floor), multiplied by 1.5 for each team shared with the replay game. Every possession from that historical game carries the same base weight. Conditional state selection and the trader's five controls then refine the draw; both baseline and adjusted runs use the same base weights. This rule is a transparent heuristic, pending date-split backtesting and calibration.

**Current target gap:** The EMR model now includes 4,732,898 eligible pregame possessions from the full S3 warehouse. A 10,000-path-per-side opening forecast took about 107 seconds of computation on the tested cluster, so the pilot used 500 paths per side. The full 178/222 one-times-speed deadline gate was paused and remains unverified; the old cluster has been terminated. The default local mode still uses its earlier cached baseline. See the [latest pilot handoff](docs/handoffs/2026-12-03-emr-online-monitor-live-pilot.md).

Prepare and run from the repository root, using the existing school AWS profile (refresh SSO first if needed):

```powershell
aws sso login --profile 699092321599_msba-699092321599-student-role
python scripts/game_monitor/prepare_game_monitor.py --aws-profile 699092321599_msba-699092321599-student-role
python -m streamlit run scripts/game_monitor/game_dashboard.py
```

The third navigation entry opens the existing Research & Review page, labeled retrospective because its current search can return documents published after this replay. A hypothetical home spread defaults to `-6.5`; no historical market spread is claimed. Adjustments remain in the browser session pending the team's operational database integration.

**Verification (2 December):** The S3 preparation completed with 223 baselines on model `simpy_empirical_v2`; real-cache replay and Streamlit scenario comparison passed. The final full offline suite passed 47 tests, including 1× playback and pause/resume behavior. A real-cache page check confirmed that playback advanced the clock while holding the first possession until its 18-second duration finished. The dashboard rejects incomplete or mismatched baseline caches. [Evidence and remaining limits](docs/handoffs/2026-12-02-game-monitor-simpy.md)

## Historical warehouse · 29 November 2026

The historical possession warehouse is available in S3. The team extracted 12,466,438 regular-season play-by-play events from RDS MySQL. Spark on Amazon EMR used HDFS for staging, reconstructed possessions by game and wrote season-partitioned Parquet to S3. The resulting `fact_possession/` table contains **4,820,532 possessions**. The [warehouse handoff](docs/handoffs/2026-11-29-full-regular-season-warehouse.md) gives the S3 path and table names.

| Outcome of the regular-season audit | Games |
| --- | ---: |
| All possessions retained | 9,603 |
| Usable possessions retained, uncertain segments excluded | 16,442 |
| Entire game excluded after quality checks | 1,346 |
| Play-by-play unavailable | 32,801 |
| **Total games audited** | **60,192** |

Play-by-play covers 26 seasons from 1996–97 through 2022–23, with 2012–13 missing and gaps within seasons. The S3 readback matched every game audit row and all 18,325 possessions in the 100-game reference batch. For a specific game, use `game_audit/` to check coverage and `excluded_segments/` to locate gaps. [Possession rule examples and validation](docs/handoffs/2026-11-29-possession-boundary-cases.md)

## Next development work

The single-game demonstration now uses conditional empirical sampling and paired points/duration/features. Next, backtest and calibrate the baseline with date-separated games; then connect saved trader scenarios and reviews to the operational databases. The mock feed still needs a real event source and measured latency before it can monitor a live game.

In parallel, a teammate is building the Trader operational database for scenario versions, effective periods, withdrawals and simulation runs. Once available, those records will feed the analytical warehouse alongside the historical game data. [Team responsibilities and integration plan](docs/handoffs/2026-11-28-parallel-historical-warehouse-and-oltp.md)

| Streamlit page | Current scope |
| --- | --- |
| Game Monitoring | Follow the replay score, clock, possession and baseline forecast, then open a scenario at the selected point. |
| What-if Simulator | Adjust five controls and compare outcomes with the baseline; persistent save/withdraw waits for OLTP. |
| Research & Review | Retrieve cited evidence with RAG; currently marked retrospective for the 2023 replay. |

The Game Monitoring and What-if pages are implemented for one replay game; persistent trader adjustments are still planned. The Research & Review page is available but retrospective for this replay. The available odds snapshots contain moneylines only, so the simulator labels its spread as hypothetical. [Product proposal](docs/proposal/DraftKings%20Project%20Proposal.docx) · [Project decisions](AGENTS.md) · [Data catalog](data/metadata/README.md)

## Folder map

```text
README.md               Setup and working rules
requirements.txt        Python packages used by the current scripts
.env.example            Variable names only; no credentials
scripts/                Runnable project code grouped by responsibility
  data_ingestion/       Source inspection, collection and database loading
  warehouse/            RDS/SQL/Spark ETL that builds the S3 warehouse
  simulation/           Model preparation and complete-game path simulation
  game_monitor/         Replay, EMR forecast service, dashboard and pace trial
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
git clone https://github.com/BarryNiu-Wahaha/beat-the-spread.git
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

The EMR monitor flow is documented in [scripts/README.md](scripts/README.md): Spark prepared a full eligible historical outcome pool once, a long-lived service ran fresh baseline and active Trader scenario paths, and the Streamlit EMR mode displayed game state, controls, and distribution plots together. The previous cluster has been terminated; the [restart runbook](docs/handoffs/2026-12-03-emr-monitor-restart-runbook.md) describes how to restore the 500-path demo from the saved S3 model. The full 1x deadline gate remains unverified.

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
