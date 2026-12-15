# NBA possession warehouse

[Portfolio overview](../../README.md) · [Full run record](../../docs/handoffs/2026-11-29-full-regular-season-warehouse.md) · [Boundary cases](../../docs/handoffs/2026-11-29-possession-boundary-cases.md)

The simulator needs a starting state and a plausible outcome. The source records individual events. A missed shot followed by an offensive rebound can belong to the same possession, so counting shots would give the simulator too many opportunities to score.

## Follow one row

The recorded replay starts with Dallas on offense against San Antonio on April 9, 2023. These fields come from the first row of the saved replay for game `0022201224`. The local snapshot is excluded from Git.

| Question | Fields from the possession |
| --- | --- |
| Which source events define it? | `period_no=1`, `start_event=2`, `end_event=8` |
| What was known at the start? | `offense_team_id=1610612742`, `start_type=period_start`, `start_seconds_remaining=720`, `start_margin_offense=0` |
| What happened? | `fg2_attempts=1`, `offense_points=0`, `duration_seconds=18`, `end_type=defensive_rebound` |

The [replay loader](../game_monitor/prepare_game_monitor.py) can use this possession to advance the observed game. At tipoff the [model builder](../simulation/build_emr_simulation_model.py#L21-L57) excludes the entire game from historical sampling by requiring an earlier source date. That distinction keeps the observed 18 seconds and zero points out of the opening forecast.

## What Spark writes

The [driver](run_emr_regular_season_warehouse.py#L23-L64) stages input events on HDFS and groups by `(season_id, game_id)` with `cogroup`. A game from the schedule can reach the audit even if it has no associated events. The job partitions the following S3 Parquet outputs by `season_id` except for the shared date and team dimensions.

| Output | One row represents | Why keep it |
| --- | --- | --- |
| `fact_possession` | One retained offensive possession | Preserve starting state, event boundaries, rule version, points, duration and attempt counts together. |
| `fact_technical_ft` | One technical free throw | Reconcile points separately from ordinary offensive possessions. |
| `excluded_segments` | One excluded interval | Retain the triggering event, reason, clock time lost and each team’s points. An interval may span multiple possessions. |
| `game_audit` | One target game | Explain retained counts, missing events or the reason for quarantine. |
| `dim_game` | One game | Link facts to game date, teams and final scores. |
| `dim_date`, `dim_team` | One date or team ID | Supply calendar fields and team labels. |
| `season_summary` | One season and audit status | Compare coverage across seasons before sampling. |

Join facts to `game_audit` and `dim_game` on `game_id`. Join `dim_team` on the relevant team ID and `dim_date` through `dim_game.game_date`. Aggregate exclusions and technical free throws to game level before joining them to game totals. Joining these detail tables directly by game would multiply rows.

## Where to inspect the quality checks

1. [Extract](extract_regular_season_data.py) — The MySQL client streams rows from the [migrated NBA source](../data_ingestion/migrate_sqlite_to_rds.py). The extractor checks for unique regular-season game IDs and writes a manifest alongside the Parquet snapshot.
2. [Reconstruct](possession_reconstruction.py#L116-L236) — A conflict can invalidate the immediately preceding possession too. The code moves that row into the gap when it shares the suspect boundary. Recovery can occur at a defensive rebound, an eligible turnover or period end. Retained time plus excluded time must equal the period length. Points must reconcile across possessions, technical free throws and gaps.
3. [Read back](run_emr_regular_season_warehouse.py#L65-L88) — Spark checks game coverage, season event counts and possession counts per game. For reference games it selects matching columns and runs `exceptAll` both ways. An extra duplicate fails this comparison even if all distinct rows match. The job writes its `verified` report after the checks.

**Limits of the evidence.** The 100-game comparison checks consistency with an earlier reconstruction. Both runs can share a rule error. Partial games may systematically omit unusual plays, and the [historical coverage record](../../docs/handoffs/2026-11-29-full-regular-season-warehouse.md) documents missing seasons. A useful next analysis would compare complete-only and combined histories on the same held-out games.
