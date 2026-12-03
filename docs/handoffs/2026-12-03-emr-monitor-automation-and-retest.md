# EMR monitor automation and current-branch retest (2026-12-03)

## What happened

The user reported that the EMR cluster terminated while they ran the simulator. Cluster `j-02063721O345EYY09L6E` ended at **2026-12-03 16:35:48 America/New_York** with EMR state reason `USER_REQUEST` / `Terminated by user request`; `AutoTerminate=false`. A separate `GetAutoTerminationPolicy` read showed `IdleTimeout=90000` seconds (25 hours) on both old and replacement clusters. The old cluster ran for only about 39 minutes from creation to termination, so this idle policy does not explain that event. Its running service Step `s-04768863MPTN5Z3Y79TM` became `CANCELLED` when the cluster ended. The project source and tests contain no EMR termination call. The student role was denied `cloudtrail:LookupEvents`, so the caller or system that made the termination request could not be identified. Do not state that the simulator terminated the cluster, or that a specific person did.

The old bridge's response at 16:34:25 was `ready` with **500 baseline paths** for state 28, before termination. A later request at 17:13:49 reached S3 after the cluster had terminated and received no new response. Thus the previous service had worked, but that later dashboard wait could not complete. The existing runbook still correctly treats a terminated cluster as unrecoverable in place.

## Reusable command

The user manually creates the cluster. On the branch to test, from the repository root:

```powershell
& 'D:/Miniconda3/envs/msba/python.exe' scripts/game_monitor/run_emr_monitor.py --cluster-id j-REPLACE --aws-profile 699092321599_msba-699092321599-student-role
```

The script validates the cluster state and Spark installation, rejects `AutoTerminate=true`, reads the separate idle auto-termination policy and rejects one too short for the smoke check, paginates through active Steps to avoid a duplicate `GameMonitor500`, checks the two saved model `_SUCCESS` markers, rebuilds the accepted 223-possession local replay, uploads this checkout's service and engine to a source-hash S3 jobs prefix, submits **one** 500-path-per-side Spark Step, and sends one scenario request through a unique S3 Bridge. It succeeds only after the matching response reports exactly 500 baseline and 500 scenario paths. It writes the Step/Bridge/source/branch/commit and timing to `.local/emr-monitor-replay/session.json`, and updates `bridge.txt` after a successful smoke check. It never creates or terminates a cluster and does not overwrite the older tested S3 jobs prefix.

To test the same running Step again without uploading or submitting another Step:

```powershell
& 'D:/Miniconda3/envs/msba/python.exe' scripts/game_monitor/run_emr_monitor.py --cluster-id j-REPLACE --aws-profile 699092321599_msba-699092321599-student-role --check-existing
```

`--launch-dashboard --port 8505` can be added to either command to open the local Streamlit server after the smoke check. Use a free port; an older Streamlit process may still hold 8504 with the previous Bridge in its environment. The automated command compares the saved session with the active Step and current local source before a recheck, so an accidental second Step or mismatched Bridge is reported instead of silently reused.

## Current-branch live result

The user-created replacement cluster `j-02782753PXBK7VG8M0U6` ran EMR `7.14.0` with one Primary, one Core, and one Task `m4.xlarge` node; the Task instance was read back as `RUNNING`. The cluster had `AutoTerminate=false` and Step concurrency 1. On branch `feature/organize-warehouse-scripts` at commit `cb9b3f5bc4476fe11ec89da3d16fd172df964e1b`, the automation uploaded the service and engine to `s3://draftkings-datalake/nba-sim/jobs/emr-online-monitor-source-c0906cdc8a0b554e/` and submitted Step `s-04609042KMKSLQHCKSQK` with Bridge `s3://draftkings-datalake/nba-sim/simulation/monitor/0022201224/session-20261203-222930-692fbc95/`.

The first real request returned `ready` with **500 baseline + 500 scenario paths**. Its service-side computation was **10.45 seconds**. S3 request/response object timestamps were 22:29:33 and 22:30:44 UTC, about **71 seconds apart**; this first request included new-Step startup and model loading. A second request to the same Step with `--check-existing` returned 500+500 paths in **18.80 seconds local round trip**, including **16.30 seconds service-side computation**. These are single observations, not evidence that the extra Task node improves latency or meets the next-possession deadline.

A real Streamlit AppTest on this branch changed 3PT weight to 1.25, clicked **Run comparison**, and displayed the two distributions with `500 baseline paths + 500 scenario paths`. After the UI request, EMR reported the cluster `RUNNING`, with exactly one `GameMonitor500` Step `RUNNING`. The full 1x replay acceptance target of **178/222 on-time starts** remains unverified. The cluster is intentionally left running for the user's dashboard test and continues to incur its normal runtime cost until they stop it.

The final `--check-existing` request on the same running Step returned 500+500 paths in **20.95 seconds local round trip**, including **17.54 seconds service-side computation**. Its session record includes the independently read 90,000-second idle policy. Offline verification uses `tests/test_run_emr_monitor.py`; the tests check terminated-cluster rejection, short idle policy, paginated duplicate Step refusal, uploaded-source Step arguments, matching response and 500+500 counts, cancellation handling, and recheck session ownership. After the final review fixes, `D:/Miniconda3/envs/msba/python.exe -m unittest discover -s tests -v` ran **76 tests: 75 passed, 1 skipped** because local Java is unavailable. `git diff --check` passed. CloudTrail access or account owner investigation is required to attribute the earlier `USER_REQUEST` termination.

## Why the replacement cluster initially looked slower

The old one-Core cluster already showed the same idle effect: its 500+500 online service took **16.64 seconds compute** after idle and **5.31 seconds compute** on an immediate second request. To compare like with like, two identical 500+500 requests were sent consecutively to the replacement cluster's same Step, opening state, 3PT weight 1.25, and four partitions. The first took **16.07 seconds compute / 18.76 seconds local round trip**; the immediate second took **4.94 seconds compute / 7.59 seconds local round trip**. The old and new clusters both use EMR 7.14.0, the same saved model, 500 paths per side, and four partitions. The earlier 16.30- and 17.54-second replacement checks were separated by other activity, so describing them as continuously warm was incorrect.

The application caches an indexed model inside each persistent Python worker (`_model_for_broadcast`). Amazon EMR defaults to Spark dynamic executor allocation, and Spark's default executor idle timeout is 60 seconds; Python worker reuse is enabled by default. Executor and worker retirement after idle, followed by model reconstruction, is a plausible explanation, **not yet a verified executor trace**. No S3 log destination is configured on either cluster and the private Spark UI has not been inspected. The available matched consecutive measurements do not show that the Task node makes the simulator slower or faster. `--check-existing` now records `check_kind=recheck`, which describes Step reuse without claiming the workers are warm.

## 2026-12-03: broaden sparse-state selection by effective sample size

During the user's manual dashboard trial, Baseline warned about effective historical sample size around 14.5 in at least one simulated state. A read-only check of another live baseline result at replay state 9 showed `min_effective_sample_size=10.93` with `broad_fallback_draws=0`. The original `CompactModel.candidates` accepted a narrow pool once its **raw** `sample_count` reached 30, while the warning used the weighted effective sample size `(sum weights)^2 / sum(weight squared)`; these could disagree. The warning reports the minimum across all sampled possessions in all paths, not the number of rows in the whole 4.7-million-possession model.

At the user's request, `CompactModel` now precomputes each pool's baseline weighted effective sample size from the already aggregated `base_mass` and `base_mass_sq`. A candidate pool is used only at ESS >=30; otherwise matching relaxes in the existing order `team -> state -> time -> start -> period -> all`. Baseline and scenario keep the same state-selection rule; scenario multipliers can still reduce effective sample size and legitimately trigger their own warning. No historical warehouse filter, model S3 data, or raw data changed. The new fallback loses some state specificity when it must broaden, so the model still needs calibration before interpreting the probabilities as reliable.

The new engine test first failed under the old rule and passed with the change. The complete offline suite ran **77 tests: 76 passed, 1 skipped** (local Java unavailable); `git diff --check` passed. Old service Step `s-04609042KMKSLQHCKSQK` was cancelled with `SEND_INTERRUPT` and confirmed `CANCELLED`; the cluster was retained. The automation uploaded the changed engine to immutable source prefix `s3://draftkings-datalake/nba-sim/jobs/emr-online-monitor-source-72d874a75d56c05b/` and submitted replacement Step `s-023061721MB9YDBMWJRT` with Bridge `s3://draftkings-datalake/nba-sim/simulation/monitor/0022201224/session-20261203-232732-dee73db6/`. Its first real request returned `ready`, 500 baseline + 500 scenario paths, **Baseline min ESS 31.62** and **Scenario min ESS 31.49**, with zero `all`-pool draws on both sides. The service computation was 5.04 seconds; request round trip was 52.22 seconds including new-Step startup. The Step was then confirmed `RUNNING`, and the local Dashboard was restarted on `http://127.0.0.1:8505` using the new Bridge. A full 1x 178/222 pace trial remains outstanding.

## Merge into main

At the user's request on 2026-12-03, `feature/organize-warehouse-scripts` was fast-forward merged into local `main` from `4cc2c33` through `2235456`; the feature branch was four commits ahead and there were no conflicts. The full suite passed on both the feature tip and merged `main`: **77 tests, 76 passed, 1 skipped** because local Java is unavailable. The feature branch is retained for history. Git integration does not restart the EMR Step or local Dashboard; the live Bridge above remains the operational endpoint until the cluster or Step changes.
