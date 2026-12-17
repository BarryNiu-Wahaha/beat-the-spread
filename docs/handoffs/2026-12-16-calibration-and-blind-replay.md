# Calibration and blind replay · December 16, 2026

> **Historical checkpoint.** The [December 17 results and replay handoff](2026-12-17-calibration-results-and-trader-replay.md) supersedes the pause, pending commands and draft status below. Preserve this record of what was frozen before the test.

**Paused by request at approximately 21:40 New York time.** Branch `feature/calibration-blind-replay`, HEAD `76a168d`. The last successful command prepared **297 test games and 54,360 starts** through March 31, 2006. **No test simulations, test metrics, automated adjustment results or human decisions exist yet.** The 40 April games remain reserved. All launched processes finished before the stop. There is no V5 worker or service to restart.

This is the current checkpoint for V5. The [V4 handoff](2026-12-16-roster-feature-evaluation.md) remains the most recent completed forecast evaluation. The existing Trader Console, optional v2 engine and demo are unchanged. No cluster, cloud data transfer, AWS configuration change, deployment, dependency installation or push occurred.

## Why this experiment

My team and I built Trader Console to let a trader put judgment into a forecast. The next question is how much a recorded, forward-looking decision adds after correcting systematic probability errors. The [earlier trader simulation](2026-12-07-trader-value-validation.md) used hindsight to construct the direction of a weight change. Its assumed success rates cannot stand in for real decisions.

V4's updated team profiles helped the final-score forecast. The five extra features helped the next possession, with uncertain additional benefit for final scores. V5 uses **the team update alone** as its reference. On the earlier October–December 2022 transfer sample, the full V4 model's nominal 80% intervals covered the total 72.19% of the time and the margin 88.75% on the first run. That motivated this study. Those games have no role in selecting the V5 calibration.

| Arm | Forecast |
| --- | --- |
| A | V4 team update, uncalibrated |
| B | A with the frozen calibration applied to its paired final-score paths |
| C | Team update with a decision for the next ten possessions by the chosen team |
| D | C with exactly the same calibration as B |

The main calibration comparison is B minus A. For trader value, compare D minus B and C minus A using the same decisions, seeds, states and path budgets. Explicit passes reuse the baseline paths exactly. Missing decisions stay missing. Retain all completed decisions, including passes, in the primary comparison. Report actively changed cases separately.

## What ran, in order

1. Created the local branch from V4 `1f6a6d6`. Inspected schedule and accepted-game counts. The archive had no fully accepted 2012–13 games. Chose an earlier chronological block outside the V2–V4 evaluation windows. The resulting evidence concerns an older NBA era and needs a future modern check.
2. Committed [the study protocol](../../data/metadata/calibration_v5_protocol.json) and [input builder](../../scripts/warehouse/prepare_calibration.py) as `41d6feb` before fitting. Used the archived November 29 warehouse and event Parquet on the local workstation. Checked audit counts, reconstructed possession order, steal and timeout flags, and kept game labels separate from model history.
3. The first development export failed strict Parquet readback on `game_date`. All 53,064 values in the first season matched when comparing values. Only the datetime resolution changed from seconds to milliseconds. The builder now explicitly casts to milliseconds before writing. The incomplete `.local/calibration-study/development/` is preserved. **Use `dev/` for the successful rerun.**
4. [Development readback](../report/calibration-v5/development-inputs.json) passed for **1,392 games and 255,219 starts** across five seasons. One 2003–04 game was excluded because the existing parser could not classify foul action 7. No foul rule was changed. The 2000–01, 2001–02 and 2002–03 seasons supplied 286, 243 and 260 initial history games. Each forecast season used its own three preceding seasons plus only earlier accepted current-season games for team updating.
5. [The replay generator](../../scripts/simulation/calibration_replay.py) reconciled clocks and official scores and simulated four starts per game. It used the Q1 and Q3 openers and the first confirmed positive-clock starts with at most six minutes left in Q2 and three minutes left in Q4. The seed prefix is `20261216` with game, start and path ID. Six local workers generated 500 paired margin and total draws per forecast. Both jobs exited successfully.
6. [The selector](../../scripts/simulation/calibrate_forecasts.py) compared eight calibration candidates with identity. The [lock](../../data/metadata/calibration_v5_lock.json), development receipts, [candidate table](../report/calibration-v5/candidates.csv), [validation summary](../report/calibration-v5/validation.json), code and tests were committed in `76a168d` **before preparing test outcomes**. The output copies matched their private sources by SHA-256. The runtime verified the protocol and mapping fingerprints.
7. After the lock, ran `prepare_calibration --stage test` once. It read back the 297 pre-April games with zero additional exclusions. The test input contains historical possession outcomes, so keep it private. No model performance was computed on those games. The user requested a stop immediately afterward.

| Role | Dates | Games | Starts in prepared data | Forecasts | Simulated paths |
| --- | --- | ---: | ---: | ---: | ---: |
| Fit calibration | Oct 29, 2003 – Apr 14, 2004 | 304 | 55,324 | 1,216 | 608,000 |
| Choose method | Nov 2, 2004 – Apr 20, 2005 | 299 | 54,752 | 1,196 | 598,000 |
| Independent test | Nov 2, 2005 – Mar 31, 2006 | 297 | 54,360 | Pending | Pending |
| Blind exercise | April 2006 | 40 scheduled and accepted | Prefixes pending | Pending | Pending |

## Validation results only

[Calibration](../../scripts/simulation/path_calibration.py) estimates where the realized score ranks in the simulated distribution. Tied ranks share probability mass. The method shrinks observed frequencies toward uniform with 100 games of prior weight. It applies margin and total factors to the original paired paths, clips their product to 0.25–4 and normalizes. This preserves the simulated score pairs. [Scoring](../../scripts/simulation/calibration_scores.py) averages within games first and uses 5,000 paired game resamples for intervals.

All eight challengers passed both development criteria. **`stage_signed_both`** had the lowest mean CRPS among candidates reducing both that error and the mean absolute coverage gap. It fits separate asymmetric maps for margin and total at each of the four checkpoints. The selected map was then refitted on all 603 development games and frozen. The following numbers are from selection on the 299 validation games using the earlier 304-game fit.

| Validation metric | A | B |
| --- | ---: | ---: |
| Mean margin and total CRPS, points | 6.407393 | 6.293866 |
| Mean absolute gap across 50%, 80%, 90% coverage for both outcomes | 7.01 pp | 2.35 pp |
| Margin coverage at 80% | 87.12% | 82.69% |
| Total coverage at 80% | 71.15% | 80.35% |

These are selection results. They cannot establish performance on the independent test, a trader advantage or financial returns. Six [offline tests](../../tests/test_path_calibration.py) passed with `python -B -m unittest discover -s tests -p test_path_calibration.py -v`. They cover ranks, ties, weight normalization, weighted CRPS against a direct pairwise calculation, passes and matched cases, and the first-half time boundary. An additional fit-file readback checked 1,216 starts and found no tied final margins. No full-suite, blind UI, end-to-end or live checks ran.

## Local files and unfinished work

All run files are under `.local/calibration-study/` and stay outside Git. The successful `dev/` and `test/` directories each have an `inputs.json` and one Parquet file per prepared season. The test Parquet digest is `c78c739e5c99b4bb72647c0006f8864858b17fc1f73328df77fce72aabf59fe0`. `fit.npz`, `validation.npz` and `select/{lock.json,candidates.csv,validation.json}` are complete. See the committed lock for both simulation hashes. Do not overwrite these files, tune on the test or repeat selection for this run.

Three **uncommitted draft files** were left in place at the stop. None has been exercised end to end.

- [blind_cases.py](../../scripts/simulation/blind_cases.py) drafts the April split into three pilot games and 37 separate study games. It uses profiles frozen through March and only first-half evidence plus the confirmed Q3 opening team. It separates participant cards from private game keys and baseline paths. No deck has been built or shown.
- [blind_decisions.py](../../scripts/game_monitor/blind_decisions.py) drafts a local SQLite decision log with prompt fingerprints, timestamps, reasons, previous-record hashes and rejection of stale submissions. It expects an explicit pass or home/away adjustment to the five controls with weights 0.8, 1.0 or 1.2. No ledger or real user entry was created.
- [blind_replay.py](../../scripts/game_monitor/blind_replay.py) drafts a loopback-only server with `/api/blind`. **The React `/blind` screen has not been implemented.** Do not use the existing full replay for blind collection. It exposes future game information.

The separate automated control in the planned test compares home possession duration in the last ten first-half possessions with the preceding ten. A drop of at least two seconds gives a 1.2× pace weight, a rise of at least two gives 1/1.2, otherwise pass. It applies for ten home possessions at Q3 opening. Keep it labeled as an automated proxy. No real decisions may be imputed from it.

## Resume only when requested

Run from the repository root in PowerShell with the existing local `msba` environment. The first pending operation is **test simulation**. The following commands are recorded for the next session and have not run.

```powershell
$py = "D:/Miniconda3/envs/msba/python.exe"
$root = ".local/calibration-study"
$warehouse = ".local/s3-backup/nba-sim/warehouse/regular-season/regular-20261129-mx2nzjyg"
$events = ".local/s3-backup/nba-sim/input/regular-20261129-mx2nzjyg/events.parquet"
& $py -B -u -m scripts.simulation.calibration_replay --warehouse $warehouse --events $events --dev "$root/dev" --panel "$root/test" --stage test --workers 6 --output "$root/test.npz"
if ($LASTEXITCODE -ne 0) { throw "Inspect the first failing checkpoint" }
& $py -B -u -m scripts.simulation.calibrate_forecasts evaluate --root $root --output "$root/evaluate"
```

1. Verify matched games and scores, effective path counts, CRPS, MAE, coverage, interval width, home-win Brier and log loss. Report uncertainty by game and checkpoint, including failures. Keep `test.json` and `automated.json` distinct from human evidence.
2. Review the untested drafts, add synthetic tests for prefix isolation, stale tickets, duplicate submissions, missing judgments and blocked outcomes. Build and test the React screen with disposable data before presenting real prompts. For future deck creation the draft command is `python -B -m scripts.simulation.blind_cases --root $root --warehouse $warehouse build --events $events`. Keep the private keys, event rows and user reasons local. Reveal outcomes only after the cohort is fully recorded.
3. Only after genuine judgments exist, evaluate C versus A and D versus B for each sealed cohort. A three-game pilot checks workflow only. Document results, update the report, README and AGENTS, and review any serving decision separately. Deeper player modeling and integration of a validated engine remain pending.
4. Earlier unrelated planning/proposal deletions and untracked presentation, report, thumbnail, image folder and script were untouched. This pause note and AGENTS update are local. No further action is scheduled.
