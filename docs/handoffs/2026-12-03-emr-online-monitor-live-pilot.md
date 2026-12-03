# EMR online monitor: single-game live pilot (2026-12-03)

> Local script paths were reorganized later on 2026-12-03. The S3 scripts and measured pilot were not changed. Current paths and test evidence: [script layout handoff](2026-12-03-script-responsibility-layout.md).

## Scope and status

- Cluster `j-0216127XF1HMCQ1D7IU` in `us-east-1`: EMR 7.14.0, one `m4.xlarge` Primary and one `m4.xlarge` Core, both private. The user created the cluster; this work did not provision another one. Do not equate this with multi-worker scaling evidence.
- Demo game `0022201224` (2023-04-09, Dallas vs San Antonio, 223 retained replay possessions). The local replay-only cache is `.local/emr-monitor-replay/` and is ignored by Git.
- Source S3 warehouse: `s3://draftkings-datalake/nba-sim/warehouse/regular-season/regular-20261129-mx2nzjyg`. No RDS ETL or raw play-by-play rebuild was run.
- Model Spark Step `s-00990721C6IMZRPGLR26` completed. Model: `s3://draftkings-datalake/nba-sim/simulation/models/0022201224/emr_conditional_v1-20261203/`. Manifest read back: 4,732,898 valid pregame possessions, including 1,797,752 from `accepted` and 2,935,146 retained from `partial`; 2,276,279 aggregated outcome-pool rows; `sample_cap=null`, `baseline_precomputed=false`. It uses the approved three-year recency half-life with 0.1 floor and 1.5 per shared team.
- Runtime now loads only the two demo teams' `team` rows plus all general fallback levels: 636,593 aggregate rows. The 100-path fixed-seed result was identical before and after this filter. Full eligible history remains represented in the general fallback groups; no 100,000-row reservoir was introduced.

## Measured attempts

All timings below are for a single real Q1 12:00 starting state, with each Monte Carlo path simulating the **whole remaining game**. The Spark Step duration includes startup and S3 report write. `simulation_seconds` excludes first model load unless stated. Reports are under `s3://draftkings-datalake/nba-sim/simulation/diagnostics/0022201224/`.

| EMR Step | Trial | Result and timing |
| --- | --- | --- |
| `s-01324561Q09FZK2V5JSG` | 1 baseline path, full model | Completed; initial probe had no S3 timing artifact. |
| `s-01654041YW4NF5RG8R8Z` | 100 baseline paths, full model | Completed. Driver loaded 2,276,279 rows in 38.5 s, about 2,578 MB RSS; program elapsed 62.1 s. |
| `s-04104322UWXJ0E5Y3QEZ` | 100 baseline paths, game-filtered runtime model | Completed with the same seeded distribution. Loaded 636,593 rows in 22.0 s, about 752 MB RSS; program elapsed 30.0 s. |
| `s-01822011JG3YDB9QIOSE` | 1,000 baseline + 1,000 Trader scenario paths; 3PT weight 1.2; 4 Spark partitions | Completed. Loaded model in 23.8 s; total program elapsed 42.5 s. Both outputs reported exactly 1,000 runs. |
| `s-04933682NWOHX0OF072T` | Two consecutive 1,000 + 1,000 requests in one Spark process | Completed. First calculation 16.2 s, second 10.0 s after worker reuse; total program elapsed 49.7 s including model load and report. |
| `s-03780041NTPU5URF5TDO` | 10,000 baseline + 10,000 scenario paths; 4 partitions | Completed. Computation 106.8 s from the opening state, program elapsed 131.8 s; both distributions reported exactly 10,000 runs. This budget is too slow for possession-paced display on this cluster. |
| `s-10174223NLGL3BRL9RK9` | Two consecutive 500 + 500 requests; 4 partitions | Completed. First calculation 11.15 s, warm second 5.35 s. Both final distributions reported 500 runs. |
| `s-07870061UHOKA9R0L8AD` | Two consecutive 250 + 250 requests; 4 partitions | Completed. First calculation 8.76 s, warm second 3.08 s. Both final distributions reported 250 runs. |

The one-core-node cluster's 10,000-per-side target is therefore **not accepted for live pace**. Per the approved fallback, the first online service used 1,000 paths per side, then the user asked to test lower budgets. The next 1x trial will use 500 paths per side, with 250 as another measured speed option. Fewer paths increase Monte Carlo noise: for example, fixed-seed baseline home-win proportions at the opening state were 0.5572 with 10,000 paths, 0.594 with 500, and 0.600 with 250. These single-seed differences do not quantify model error, but show why small changes in plotted probabilities need caution. No path budget has passed the 178/222 gate yet.

## Local dashboard connection and current service

- EMR nodes have no public DNS/IP. `ssm:DescribeInstanceInformation` returned AccessDenied for the student role; no Session Manager tunnel was established. The newly added IAM-protected S3 bridge passes the latest request and response under `s3://draftkings-datalake/nba-sim/simulation/monitor/0022201224/session-20261203/` without exposing an HTTP listener or token. The local dashboard uses `GAME_MONITOR_SERVICE_URL` set to that prefix and the AWS profile in `AWS_PROFILE`.
- First long-lived service Spark Step `s-09682333DJ6XV4QMUQ8M` used `--paths-per-side 1000 --partitions 4`; it was intentionally cancelled after the page check to isolate lower-budget benchmarks. It loaded the runtime model once, sent independent path batches to Spark executors, and rejected stale state results.
- Replacement 500-per-side service Spark Step `s-068979425D5ZCFHBPCJE` was RUNNING when checked, using S3 bridge `s3://draftkings-datalake/nba-sim/simulation/monitor/0022201224/session-20261203-500/`. Local Streamlit was restarted on port 8504, process ID 34764, and returned HTTP 200. Two real local requests returned exactly 500 baseline and 500 scenario paths: after idle, 19.11 s end to end (16.64 s EMR compute); immediately next, 6.41 s end to end (5.31 s EMR compute).
- A real local S3 request returned 1,000 baseline and 1,000 adjusted outcomes in 25.72 s end to end; a later idle-separated request returned in 24.92 s, of which service-side computation was 21.69 s. A further two-request local test returned in 26.80 s (23.72 s compute) after idle, then 13.61 s (10.21 s compute) immediately afterward. The cold/idle requests miss an 18-second next-possession deadline; even the hot request can miss shorter possessions. These figures include the local-to-S3-to-EMR round trip and must not be replaced with the faster Spark-only benchmark.
- Local Streamlit process was started on port 8504 and `curl -I http://127.0.0.1:8504` returned HTTP 200. A real S3-backed Streamlit AppTest reported exactly two pages (`Game Monitoring + Simulator`, `Research & Review`), then displayed the EMR baseline distribution after 17.3 s of polling and both baseline/scenario curves after a Trader comparison click and another 11.0 s of polling. This verifies the Streamlit rendering path with real EMR results; it is not a browser screenshot or the full 1x replay. Its forecast ownership check prevents an older possession result from appearing as current.
- Focused offline client/service tests passed 7/7 after adding the S3 bridge; the touched Python files compiled. This was an earlier checkpoint; the later full-suite result is below.
- After the progress recorder and cached local S3 client were added, the complete offline suite passed **67 tests with one local Spark fixture skipped** because Java is absent. `git diff --check` passed. The Streamlit AppTest with real EMR results was successful; a direct browser screenshot remains unverified.

## Paused 1x replay

The real 1x 500-per-side scenario replay started in a hidden local process (PID 17188), then **the user asked to stop it to try the dashboard manually**. The verified benchmark process was stopped; the EMR service and local Streamlit were left running for the user's test. Progress remains at `.local/emr-monitor-replay/pace-500-progress.jsonl`: **52 of 59** evaluable starts were on time at the stop point. There is no final report and **no 178/222 acceptance result**. It used the home team's 3PT weight 1.2 for the rest of the game and a hypothetical home spread of -6.5. The target remains at least 178 of 222 next-start deadlines. Restart the full 1x benchmark only when the user asks to resume and the dashboard is not being operated simultaneously; sharing one S3 bridge would invalidate timing. At the pause check, service Step `s-068979425D5ZCFHBPCJE` was `RUNNING` and local `http://127.0.0.1:8504` returned HTTP 200.

After the user's demo, cluster `j-0216127XF1HMCQ1D7IU` was confirmed `TERMINATED`. The old service Step is therefore gone. The stale local Streamlit process (PID 34764) was verified and stopped. **Post-termination recovery check passed:** the saved S3 model's `manifest/_SUCCESS` and `outcome_pool/_SUCCESS` objects and the S3 job scripts were readable; replay-only preparation rebuilt an accepted 223-possession game cache in `.local/emr-monitor-recovery-after-termination/`. The source warehouse and model were not rebuilt. See the linked restart runbook for a new cluster and new bridge session.

## Next work

1. Use the restart runbook to create a new cluster when the user wants the dashboard again. When requested, resume a fresh full 1x replay against the 178/222 on-time gate; do not claim success from the partial 52/59 run or AppTest chart.
2. The 500/side end-to-end response was measured above; the 250/side S3 round trip and full-game gate are not. Keep the actual path count visible on the chart.
3. If the target still fails, optimize worker reuse/S3 turnaround or evaluate additional Core/Task compute capacity only after budget and authorization are clarified. The current one-Core run does not establish multi-node scaling.
4. Update this handoff, `AGENTS.md`, and `scripts/README.md` with measured acceptance, local launch steps, and any service stop/cluster state. The user later directed a merge into `main` on 2026-12-03; the feature branch remains available.

Earlier design and code status: [2026-12-02 game monitor handoff](2026-12-02-game-monitor-simpy.md). This document supersedes its statements that no EMR model or live service has been run; it does not supersede its agreed model and latency criteria.

For independent recovery after terminating this cluster, follow the [500-path EMR restart runbook](2026-12-03-emr-monitor-restart-runbook.md). It uses the persisted S3 model and scripts and a fresh bridge session; this pilot document preserves measurements and limitations.
