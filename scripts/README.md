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
- `prepare_game_monitor.py`: read the pinned S3 batch once, validate the single replay game, and prepare local historical samples and baseline forecasts.
- `game_simulation.py`: SimPy mock feed and conditional Monte Carlo remaining-game engine.
- `game_dashboard.py`: one Streamlit app with Game Monitoring, What-if Simulator, and retrospective Research & Review navigation. Run `python -m streamlit run scripts/warehouse/game_dashboard.py` after preparation.

## `RAG/`

Research corpus chunking, vector indexing, retrieval, and the Research & Review Streamlit page.

- `build_parent_child_chunks.py`: build child retrieval windows linked to parent passages.
- `research_vector_index.py`: build and query the local Qdrant index.
- `research_dashboard.py`: run the Research & Review interface with `python -m streamlit run scripts/RAG/research_dashboard.py`.

Credentials must come from environment variables or hidden prompts. Do not place passwords, API keys, database URIs, or AWS credentials in these files.
