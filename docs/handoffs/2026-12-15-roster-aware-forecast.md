# Roster-aware forecasts · December 15, 2026

**December 16 update.** [The completed v4 study](2026-12-16-roster-feature-evaluation.md) supersedes the pause and resume checklist below. The export and AWS observations remain the December 15 record.

**Paused at the user's request at 14:32 New York time.** The local player-event export finished and no job remains running from this session. The next experiment is on `feature/roster-aware-forecast`, branched from `7f4e34b`. Changes from this session are local and uncommitted. No push or deployment.

## Decision and evidence

The user approved keeping league history for rare situations, refreshing team profiles before each game and measuring changes in player participation. The [shooting audit](../report/possession-features-v3/README.md#how-much-did-the-shooters-change) found that 46.6% of the 86,682 attempts sampled in 2022–23 through December came from players with no recorded attempt for that team two seasons earlier. That measures shot volume. It motivated the experiment and does not establish a forecast improvement.

The [v3 handoff](2026-12-15-context-knn-study.md#emr-possession-feature-etl-and-selection) remains the latest completed modeling result. This note only updates the next experiment and cloud preflight. The existing Trader Console and models are unchanged.

## Where work stopped

- The archived Spark event extract lacks player IDs. The new local [exporter](../../scripts/warehouse/export_rotation_events.py) opened `data/raw/nba.sqlite` read-only and finished with exit code 0. The private output is in `.local/roster-study/source/`. Keep it out of Git.
- `source.json` records **11,440 regular-season schedule rows** and **3,993,292 selected event rows**. The schedule covers 2006–07 through 2011–12 and 2019–20 through February 28, 2023. The event extract includes a separate Dallas replay, `0022201224`. Its identifying fields are in `fixture.parquet`, outside `schedule.parquet`. The `players/` directory is partitioned by season. These counts describe extraction only.
- No lineup reconstruction, minute reconciliation, player feature selection, new holdout, model comparison or demo test ran. The inactive-player table lacks an announcement timestamp. Leave availability unknown without a source dated before the forecast.

## AWS@Emory preflight

The CLI could read the previous cluster in `us-east-1`. Cluster `j-02339781TP5WZLAFPPJ5` remained terminated. The active-cluster query returned zero. **No new cluster, S3 upload, security-group edit or account-policy change occurred.**

The previous cluster used EMR 7.14.0 with one on-demand `m4.xlarge` each for primary, core and task. The three instances had no public IPs. The primary security group already contained both requested rules, TCP ports 0–65535 and all protocols from `0.0.0.0/0`. The worker group had neither. This describes the observed configuration only. Reachability from the internet was not established.

Regional EMR Block Public Access was enabled with a port 22 exception. [AWS documents its scope](https://docs.aws.amazon.com/emr/latest/ManagementGuide/emr-block-public-access.html) for public subnets. The [school guide](https://github.service.emory.edu/GBS/student-technology-tools/blob/main/docs/aws/EMR/emrAWSEmory.md) still required separate authentication, so the reported course requirement could not be independently confirmed.

## Resume when requested

1. Start from the saved extract. Check duplicate event keys, player and team IDs, substitution order, five-player coverage and minutes against team totals. The exporter requires a fresh output directory if repeated.
2. Separate prior completed-game summaries from the current game's observed events. Never use later substitutions to infer an earlier lineup. Keep Dallas out of fitting and scoring. Freeze the comparison and a new evaluation window before scoring. The 2018–19 and March–April 2023 test windows remain closed to tuning.
3. Compare the frozen baseline with refreshed team profiles and then player continuity. Report next-possession Brier and final margin and total CRPS by game, including uncertainty and missing-data coverage.
4. If a cloud run is needed, recheck the subnet, security groups and school guidance. Reuse only the required configuration and Spark, omit cloned steps, and submit only the new job. Preserve results in a new private prefix. Verify readback and confirm no other jobs remain before terminating the new cluster.
