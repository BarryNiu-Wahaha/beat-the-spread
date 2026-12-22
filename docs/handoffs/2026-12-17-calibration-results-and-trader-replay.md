# December 17 · Calibration results and trader replay

**December 22 closeout.** The project ends with the reported V5 results. The [portfolio README](../../README.md) connects the Dallas replay, possession reconstruction and held-out calibration results. Participant testing is no longer an active next step. Kalman-filter player ratings are a possible future study.

The local branch `feature/calibration-blind-replay` completed the test registered in `41d6feb` with the calibration frozen in `76a168d`. This supersedes the [December 16 pause](2026-12-16-calibration-and-blind-replay.md). Start with the [portfolio overview](../../README.md), [results and plots](../report/calibration-v5/README.md) and [demo guide](../game-desk-demo.md).

## Forecast performance

The team-updated baseline produced 594,000 paths across 297 games and four checkpoints per game from November 2005 through March 2006. Calibration reduced average margin and total CRPS from 6.207 to 6.132. The paired 95% interval for the difference was −0.142 to −0.009 points. Total coverage at 80% increased from 72.4% to 79.8% while the average interval widened by 6.46 points. Home win Brier score rose slightly. Applying a mechanical halftime pace change in 190 games added 95,000 paths. Its effect on CRPS was inconclusive.

### Reading the 80% interval

For an interval of 170–205 points, a final total of 192 counts as covered and 210 falls outside. Endpoints count as covered. Across 1,188 checkpoint forecasts, 948 calibrated intervals contained the final total (79.8%) and 240 missed (20.2%). Misses include both tails. Each game's four forecasts share one final score. A single game contributes a hit or a miss at each checkpoint. [Held-out scores](../report/calibration-v5/test.json)

## Reproduce the run

From the repository root in the existing msba environment, the successful study uses these private inputs. Preserve existing outputs and use unused destination names for new runs. Earlier development and input preparation are documented in the December 16 handoff.

```powershell
$root = ".local/calibration-study"
$warehouse = ".local/s3-backup/nba-sim/warehouse/regular-season/regular-20261129-mx2nzjyg"
$events = ".local/s3-backup/nba-sim/input/regular-20261129-mx2nzjyg/events.parquet"
python -B -m scripts.simulation.verify_calibration --root $root --warehouse $warehouse --events $events --output "$root/recheck.csv"
```

The six-worker test simulation, frozen evaluation and independent score audit completed locally. The two CRPS calculations agreed within 6.6 × 10⁻¹³ points. Published aggregates matched their private copies by SHA-256. The plotting script reads only the published test JSON. To recreate a missing console snapshot, run `python -m scripts.game_monitor.calibration_forecast --root $root --warehouse $warehouse --events $events`.

The four-checkpoint console uses the first eligible game by date and game ID, Indiana at Orlando. Each checkpoint reproduced the 500 original paths. Browser checks covered raw and calibrated views, a ten-possession scenario, and reset when switching checkpoints. The Dallas local KNN replay also returned 500 paths per side and advanced successfully. Fictional practice passed with Python site packages disabled. Across eight relevant modules, 55 offline tests passed. The branch and artifacts are local. AWS resources and the user's pre-existing working-tree changes were preserved.

## Record real decisions

All 20,000 baseline paths for the three pilot games and 37 study games reproduced from the issued prompts. Both cohorts currently have zero decisions. Use the build described in the demo guide, or use the verified workstation build directly.

```powershell
python -B -m scripts.game_monitor.blind_replay --folder "$root/blind/pilot" --dist "$root/ui-final"
```

Open http://127.0.0.1:8615/blind. Record each judgment in order using the first-half evidence and raw forecast. A pass counts only when explicitly recorded. The private SQLite log stores the ticket, weights, reason and UTC timestamp. Complete each cohort before scoring. Use the pilot to check workflow. Report the 37-game study separately with game-level paired uncertainty. The evaluator checks completion and reproduces the baseline before reading cohort scores.

```powershell
python -B -m scripts.simulation.blind_cases --root $root verify --cohort pilot
# After the three genuine decisions have been recorded
python -B -m scripts.simulation.blind_cases --root $root --warehouse $warehouse evaluate --cohort pilot --output "$root/pilot-results.json"
```

For the main study use the study folder, cohort and a fresh output name. Keep participant reasons and private game keys local. Modern-era transfer, calibration between checkpoints, verified player availability and human decision value remain open. Future model selection needs fresh games outside the evaluated windows.
