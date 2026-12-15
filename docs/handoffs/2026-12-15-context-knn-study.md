# Context KNN and Trader Console · December 14–15, 2026 (New York)

## Decision after the holdout

Keep Context KNN optional on `feature/context-knn-study`. The [results and chart](../report/context-knn-v2/README.md) cover 148 accepted games from March 1 to April 9, 2023. Three engines each ran 500 paths at four regulation starts, for 1,776 forecasts and 888,000 paths. The original run finished after the host reconnected. The report generator checked the saved panel against the summary. SHA-256 of the local `forecasts.csv` is `18e45c37980f564ac6efe3c85e75654e25f53ff79ba7f849f7827103a6c6b058`.

Mean margin and total CRPS was 7.408 for Context KNN. The paired difference was −0.175 points versus conditional (95% interval −0.322 to −0.024) and −0.004 versus standardized KNN (−0.129 to +0.125). Next-possession Brier improved against both. The earlier KNN still had slightly lower total MAE. These results measure automatic forecasts. To test the value of human judgment, record trader inputs before revealing later plays, retain the unchanged forecast and compare by game. Reserve a fresh time window for subsequent testing.

## Scope and Git history

The goal is to bring human judgment into the prediction loop while keeping a measurable automated baseline. This study evaluates retrieval without hindsight-assisted trader calls. The [December 7 results](2026-12-07-validation-run-ledger.md) remain a separate experiment. The [portfolio handoff](2026-12-14-portfolio-closeout.md) still covers contributor history, scope and earlier UI evidence.

| Location | Record |
| --- | --- |
| GitHub `main` | Verified `ebe1ce9` for “My team and I built…” and the original standardized state KNN, `5b68b58` for the clickable thumbnail and corrected YouTube links, then `3f82a62` for Trader Console and Intelligence Hub. YouTube reported 2:55 and 9:41, rounded to three and ten minutes in the README. Original media retains earlier labels. |
| `feature/context-knn-study` | `7c89de4` froze the [selection lock](../../data/metadata/context_knn_v2_lock.json) and evaluator before scoring the holdout. `314571e` introduced optional local serving. `b0f6357` brought the main-branch labels into the experiment. Default EMR behavior remains conditional. |
| Scope | Existing planning/proposal deletions, untracked report materials and original thumbnail remained outside the commits. A temporary worktree separated the naming update from the running evaluation and was removed after the merge. |

## Evidence and decisions

See the [study report](../report/context-knn-v2/README.md) for the method, uncertainty and results. The [original KNN](../../scripts/simulation/knn_state_model.py) retrieves state groups for each simulated possession. The challenger uses league state groups with finer late-clock bands and smoothed team, opponent and home/away profiles. Both retain full paired outcomes through the same simulation loop.

- A made free throw describes how a new possession began. Predicting from an awarded shot in progress would require shooter, attempts remaining, bonus status and retained-possession rules. The model never treats a future free throw as known at the start. A turnover or rebound creates an opportunity for transition play. Neither confirms a fast break.
- The first validation diagnostic kept just 25 games after event-number and naive replay-score checks. The audited warehouse orders by game clock and records technical points separately. The revised evaluator uses the technical ledger and prior completed periods at quarter starts, verifies the final score and period durations, and uses published start margins for one-step scoring. It retained all 191 accepted validation games with 154 technical points, including 188 rows whose end event ID precedes their start ID. Neither this diagnostic nor feature selection used March–April targets.
- All 24 validation scores reproduced. Across 38,058 positive-clock validation starts, portable and source-model next-outcome probabilities agreed within absolute tolerance 1e-12. Profiles also use history in cells below the retrieval threshold. Of 614,168 training rows, 611,737 belong to 376 direct sampling groups meeting ESS ≥30.
- The [local API](../../scripts/game_monitor/context_forecast.py) was checked in process using the recorded Dallas replay, 500 baseline and 500 scenario paths per state. At zero-based indices 0 (opening), 18 (after a made free throw) and 27 (after a turnover), Dallas 1.25× three-point weighting for the rest of the game changed the three-point possession shares from 34.82% to 39.73%, 33.94% to 39.31%, and 34.42% to 39.17%. The opening denominators were 48,832 and 48,550 sampled possessions. These are sensitivity checks, distinct from the original EMR screenshot.
- The React build succeeded. The initial offline suite reported 121 tests, OK with one local Spark fixture skipped for missing Java. The standalone naming worktree also passed 13 dashboard/API tests. No browser smoke, live bridge recheck or 178/222 replay timing trial was run. The optional engine is local only.

## Late-game follow-up after commit `455c7cf`

The [follow-up and references](../report/context-knn-v2/README.md#follow-up-on-free-throws-in-close-games) connect endgame tactics research to one observable feature. The original margin bucket combined small leads, ties and deficits. The [research sampler](../../scripts/simulation/endgame_context.py) estimates a signed-margin adjustment for offensive free throws from 2,370 training starts. In the final minute of Q4 or overtime with an absolute margin of at most two, the adjustment brought the predicted FT rate for a leading offense from 35.4% to 50.0% against 36/68 observed. On 140 qualifying validation starts across 43 games, equal-game joint Brier went from 0.8461 to 0.8188. The validation slice informed the idea. It remains exploratory, outside the deployed code path and the 148-game test. A new evaluation needs untouched games. The next candidate for transition opportunities is a recorded steal at the previous boundary, subject to a source-event audit.

The report verifier now accepts either CRLF or LF for the lock, with a regression check rejecting changed values. Both the Git blob and the working copy passed against the recorded hash. Recomputed panel aggregates matched the report. The subsequent offline suite reported 126 tests, OK with the same Spark class skipped because Java was unavailable.

## Turnover follow-up after commit `42ffde0`

The [turnover study](../report/context-knn-v2/README.md#follow-up-on-turnovers-and-transition-opportunities) completed the source audit proposed above. For an interview, follow the [reconstruction boundary](../../scripts/warehouse/possession_reconstruction.py#L195-L216) into the [event join](../../scripts/simulation/turnover_context.py) and [two-possession regression test](../../tests/test_turnover_context.py). Removing 21 identical copies before matching avoided a duplicate-key join. All 84,592 training starts, 87,887 training ends and 5,098 validation starts after turnovers matched. An explicit steal on the receiving team's side distinguishes a potential transition opportunity. A missing credit leaves the play type unconfirmed.

Among 5,093 positive-clock validation starts after turnovers, points-and-duration Brier fell from 0.88974 to 0.85370 with the split. Across all 38,058 validation starts it went from 0.88392 to 0.87910, and to 0.87901 when combined with the late-game feature. Neither addition touched the March–April holdout, production launcher or local Trader Console model. Before integration, verify when steal credits become available in the feed, handle delayed corrections, preserve the original turnover fallback on missing data and compare on new games. The offline suite reported 130 tests, OK with the Java-dependent class skipped.

## Reproduction

From the repository root in PowerShell, use the existing `msba` environment. This run used Python 3.12.13, NumPy 2.5.1, pandas 3.0.3, PyArrow 25.0.1 and Matplotlib 3.11.2 for plotting. The study uses pandas explicitly. The default EMR monitor does not import the optional analysis modules. The private source is a local copy of the [November 29 warehouse](2026-11-29-full-regular-season-warehouse.md). The application and model inputs are excluded from Git.

The following commands use new output directories so they cannot overwrite the recorded run. Selection uses training and validation only. The evaluator uses the committed lock. Repeating the held-out run would be a reproducibility check on a now-seen test set. Use a new untouched window for any further model selection.

```powershell
$Warehouse = '.local/s3-backup/nba-sim/warehouse/regular-season/regular-20261129-mx2nzjyg'
$Events = '.local/s3-backup/nba-sim/input/regular-20261129-mx2nzjyg/events.parquet'
$Lock = 'data/metadata/context_knn_v2_lock.json'
python -m scripts.simulation.select_context --warehouse $Warehouse --output .local/reproduction/selection.json
python -m scripts.simulation.context_artifact --warehouse $Warehouse --output .local/reproduction/model
python -m scripts.simulation.context_diagnostics --warehouse $Warehouse --model .local/reproduction/model --output .local/reproduction/validation
python -m scripts.simulation.evaluate_context --warehouse $Warehouse --lock $Lock --output .local/reproduction/test
python -m scripts.simulation.report_context --run .local/reproduction/test --output .local/reproduction/figures
python -m scripts.simulation.endgame_context --warehouse $Warehouse --output .local/reproduction/validation/endgame-validation.json
python -m scripts.simulation.turnover_context --warehouse $Warehouse --events $Events --output .local/reproduction/validation/combined-validation.json
python -m unittest discover -s tests -v
npm --prefix web/game-desk run build
```

For interactive use, follow the [local Trader Console guide](../game-desk-demo.md#local-context-knn). Here the cache and model already exist, so only the final launch command is needed. The replay JSON hash matched the earlier 223-possession snapshot. Local artifacts are relative to `.local/`.

| Path | Contents |
| --- | --- |
| `context-v2-model/` | `pool.parquet` (1,211,055 bytes, SHA-256 `f4e0e87d2753bc4f41a788e25f65cfd872f20b92cfc299c1362d217b0cf94621`) and `manifest.json` (43,181 bytes, SHA-256 `1d1a94f6968f239e5424f965c30903559ebe335a06322f19884e96eecd1132dc`). Retain both files together. |
| `context-replay/`, `context-replay-check.json`, `context-rerun-check.json` | Rebuilt snapshot, three API summaries and their repeat with start-type explanations. Forecast metrics were identical. |
| `context-diagnostics/` | Validation profile contrasts, start-type coverage, `endgame-validation.json` and `combined-validation.json`. The earlier turnover-only export is superseded by the combined file, which includes both comparisons. |
| `context-knn-holdout/` | Per-checkpoint forecast and score panel in `forecasts.csv`, with aggregate `summary.json`. |
| `context-offline-suite-final.log`, `context-suite-endgame.log`, `context-suite-combined.log` | Initial and follow-up offline test records. |

The optional local panel identifies the current start type and neighbor count. Hover text shows raw history support before weighting. For the three Dallas checks, all seven neighbors matched the start type, drawing on 10,392, 14,182 and 22,426 rows respectively. These counts apply only to the first lookup. The achieved-rate denominator counts simulated team possessions across paths. Commit `af99084` records the exporter and report tools. After adding the explanation in `d56f09d`, another 15 context/API tests and the Vite build passed.

## Feature inventory and next candidates

The [local K=7 engine](../../scripts/simulation/context_knn.py) ranks historical groups by game phase, period clock, offensive margin and possession start type. It then reweights the points-and-duration distribution using home/away, offense and opposing defense profiles. Age weights favor recent history relative to the training cutoff. The five trader controls adjust scenario draws. The [older K=3 study](../../scripts/simulation/knn_state_model.py) restricts neighbors by offense and period. The default EMR replay still runs the conditional baseline. Neither the steal split nor the signed late-game adjustment is enabled in the local replay.

On December 15 a read-only join checked distinct `dim_game.game_id` values against the original SQLite database. Counts below cover all warehouse game IDs in each window, including games outside the modeling sample. A match indicates at least one source row for the game. No model was refit or scored in this inventory.

| SQLite source | Oct 2019–Dec 2022, 3,915 games | Jan–Feb 2023, 385 games | Candidate inputs |
| --- | ---: | ---: | --- |
| `game` | 3,915 | 385 | Prior team and opponent three-point attempt share, free throws per field goal attempt, offensive rebound share and turnovers. Derive rest days from the schedule. |
| `other_stats` | 3,331 | 322 | Prior fast-break, second-chance, paint and points-off-turnovers averages. These are game totals. A possession still needs an event-level signal. |
| `inactive_players` | 3,555 | 343 | Possible availability signal after checking announcement times. Missing rows leave status unknown. |
| `officials` | 3,555 | 343 | Possible prior crew foul tendencies after confirming assignments were available at prediction time. |

Start with rolling team and opponent profiles over prior completed games, rest and back-to-backs. Compare each addition separately. For live state, reconstruct bonus and foul counts from events and compare recent pace and shot mix against pregame rates. Update those variables inside each simulated path from its own draws. Player minutes and lineups require substitution reconciliation. Current-game final box scores, upcoming shots and future substitutions are unavailable at the forecast boundary. These are candidates only. The March–April test window remains closed to tuning.

## AWS@Emory

The CLI host restarted while the local evaluation ran. The original Python process and CSV were still present after reconnection, with 127 complete games at the first check. No second model selection or test run was started. A subsequent Git remote check reconfirmed GitHub `main` at `3f82a62`. The Emory GitHub request timed out on the later network.

On December 15 the user clarified that spending may exceed the original $15 limit. No replacement ceiling was specified. The immediate request was a feature inventory. No new cloud operation was performed for that review. For a future paid run, scope the workload and cost first. The user suggested reusing a previous cluster configuration with only necessary applications.

Earlier, the student AWS profile authenticated. A read-only check found the previous pilot terminated, and the private S3 warehouse verification marker was accessible. No AWS compute, paid capacity, S3 writes or security-group changes were made. No new AWS resource charge is claimed or measured.

The [course repository](https://github.service.emory.edu/GBS/student-technology-tools) and [AWS@Emory EMR instructions](https://github.service.emory.edu/GBS/student-technology-tools/blob/main/docs/aws/EMR/emrAWSEmory.md) redirected to enterprise sign-in. The API returned 401, Git HTTPS lacked an authenticated session, and SSH host trust was unavailable. The local course links and separate PySpark lab PDF do not establish those requirements. Obtain authorized access or a local copy before provisioning. AWS credentials do not supply Emory GitHub authentication.

The user relayed a possible school requirement for all TCP and all traffic from Anywhere IPv4. This was not independently verified. The local engine and S3 bridge need no public inbound endpoint. [AWS recommends limiting access to required protocols and trusted clients](https://docs.aws.amazon.com/emr/latest/ManagementGuide/emr-security-groups.html). Confirm any course-specific network exception with the administrator before making changes. Do not reuse old cluster IDs, sessions or credentials.

After the guidance is available, prefer an isolated, private, versioned model prefix in the existing project bucket if permitted. Verify both files by SHA-256 after readback. The local model runs without provisioning a cluster. Moving this engine to Spark would need an explicit packaging and executor-memory check and a new comparison against the locked local model. The original monitor launcher still deploys the original engine.
