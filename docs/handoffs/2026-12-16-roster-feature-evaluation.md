# Refreshing team profiles and measuring player participation · December 16, 2026

**Local research branch `feature/roster-aware-forecast`, based on `7f4e34b`.** This completes the [December 15 pause checklist](2026-12-15-roster-aware-forecast.md) for the local experiment. Keep the [v3 record](2026-12-15-context-knn-study.md) as the reference for the earlier EMR work. No new cluster, remote reads, S3 writes, network changes, deployment or push were needed. The recorded demo and the optional v2 launcher are unchanged.

[Results and chart](../report/roster-forecast-v4/README.md) · [Study plan](../../data/metadata/roster_forecast_v4_protocol.json) · [Frozen selection](../../data/metadata/roster_forecast_v4_lock.json)

## Decision

Give **team-specific updating** priority in a future final-score trial. Retain **the update plus five features** as the locked next-possession candidate. The latter is the registered primary comparison. Choosing a production engine from the observed final-score results would need fresh evaluation.

| Experiment | Evidence |
| --- | --- |
| Selection | `c5f3ce1` registered the plan. Across 624 games and 116,056 starts in 2009–10 and 2010–11, the [seven team alternatives](../report/roster-forecast-v4/teams.csv) favored `update`. The [forward search](../report/roster-forecast-v4/forward.csv) kept 5 of 15 effects. `1e00d8d` locked them before testing. |
| Historical test | 258 games, 47,642 starts in 2011–12. The locked model lowered joint Brier by 0.001118 versus v3. On 80 games, scheduled mean margin and total CRPS was 6.414 for v3, 6.203 with the team update and 6.222 with all five additional features. |
| Transfer check | 240 games, 48,005 starts from October 19 through December 31, 2022. Brier fell 0.000912. The three scheduled scores were 6.721, 6.586 and 6.606. This era appeared in earlier work. Treat it as a diagnostic. |
| Additional checks | [League controls](../report/roster-forecast-v4/refresh-controls.json) held team sample sizes constant on development games. Team-specific information helped beyond substituting a league average. The [points and duration plot](../report/roster-forecast-v4/feature-effects.png) comes from a post-selection breakdown. The clock helped most with time. Recent shot leader presence showed a small points signal, with an inconclusive joint effect in 2022. |

The [sampler](../../scripts/simulation/roster_model.py) retains v3's K=7 league retrieval, venue adjustment, steal credit, late free-throw weighting and previous timeout. [Team profiles](../../scripts/simulation/roster_history.py) refresh after each accepted game using the preseason profile as a prior. The five additions are `clock_detail`, `quarter`, `previous_duration`, `late_pressure` and `leader_on`. Missing players receive a neutral adjustment. The live lineup applies to one simulated draw. Later states use only the sampled path.

## Engineering checks

- An archived Spark extract lacked player IDs. The existing read-only SQLite export supplied 3,993,292 selected events and 11,440 scheduled games plus the isolated Dallas fixture. The [rotation job](../../scripts/warehouse/build_rotation_history.py) removed 134 exact duplicate projections, processed 431,588 substitutions and found no remaining conflicting event keys. The schedule and warehouse agreed on team IDs and dates.
- In 22,880 team-games, 20,507 matched box-score shot attempts and 20,062 matched total player seconds. Of the failures, 2,372 team-games had no projected events. Among those with events, one team missed the shot check and 446 missed the minutes check. Unusable measures were left out. Aggregate minutes cannot verify individual identities.
- At 557,260 of 800,646 starts both lineups could be inferred from prior actions. [Preparation](../../scripts/warehouse/prepare_roster_inputs.py) excluded all 223 Dallas starts and checked one-to-one boundary keys, leaving 800,423 starts across 4,154 games in ten seasons. Only 34,139 historical and 33,972 transfer scoring starts had enough information for `leader_on`. All 2,023 period openings across the two panels had unknown leaders and no previous duration.
- The [development check](../../scripts/simulation/verify_roster.py) compared analytic probabilities with sampler weights on 82 starts, including timeouts and close finishes. Maximum absolute disagreement was below 9 × 10⁻¹⁵. Five path IDs agreed in reverse execution order. The [score audit](../../scripts/simulation/audit_roster_results.py) checked input and forecast hashes, game membership, actual scores, per-game Brier and paired path summaries.
- The primary simulations covered 400 distinct starts per panel, three arms and 250 paths each. The 600,000 total includes 480,000 scheduled paths and 120,000 separate timeout paths. No skipped checkpoints. Repeated simulation batches use the same games and add no independent game evidence.
- [Simulation noise check](../report/roster-forecast-v4/README.md#how-sensitive-are-the-results-to-simulated-paths) used path IDs 0–249 in the original and 250–499 and 500–749 in two supplemental batches. All six runs completed, totaling 1.8 million paths. Averaging the three scores per game, the update reduced scheduled CRPS versus v3 by 0.196 and 0.125 points. Adding the five features changed CRPS versus the update by +0.015 and +0.012 with both intervals spanning zero. The audits retain the forecast hashes and the intervals by comparison.

## Reproduce locally

Run from the repository root in the existing `msba` environment. This run used Python 3.12.13, NumPy 2.5.1, pandas 3.0.3, PyArrow 25.0.1 and Matplotlib 3.11.2 for the chart. The SQLite source, [warehouse snapshot](2026-11-29-full-regular-season-warehouse.md), raw event Parquet and local study folders are private. A fresh checkout alone cannot run the data pipeline.

The original outputs live under `.local/roster-study`. Keep them intact. The commands below use a fresh root. To reuse prepared data, point `$inputs` at `.local/roster-study/prepared-a` and skip the three warehouse steps. Each creator expects an unused destination. Stop at the first failing command.

```powershell
$warehouse = ".local/s3-backup/nba-sim/warehouse/regular-season/regular-20261129-mx2nzjyg"
$events = ".local/s3-backup/nba-sim/input/regular-20261129-mx2nzjyg/events.parquet"
$root = ".local/roster-reproduction"
$inputs = "$root/prepared-a"
python -m scripts.warehouse.export_rotation_events --database data/raw/nba.sqlite --output "$root/source"
python -m scripts.warehouse.build_rotation_history --source "$root/source" --warehouse $warehouse --events $events --output "$root/rotations-a"
python -m scripts.warehouse.prepare_roster_inputs --source "$root/source" --warehouse $warehouse --rotations "$root/rotations-a" --output $inputs
python -m scripts.simulation.select_roster_features --inputs $inputs --warehouse $warehouse --output "$root/selection-a"
if ($LASTEXITCODE -ne 0) { throw "Selection failed" }
if (Compare-Object (Get-Content "$root/selection-a/selection.json") (Get-Content "data/metadata/roster_forecast_v4_lock.json") -SyncWindow 0 -CaseSensitive) { throw "Selection differs from the lock" }
python -m scripts.simulation.verify_roster --inputs $inputs --warehouse $warehouse --events $events
python -m scripts.simulation.audit_team_update --inputs $inputs --warehouse $warehouse --output "$root/refresh-controls.json"
```

Verification checks byte-level Parquet hashes for the development seasons. Different writers or snapshots can change those hashes. Investigate discrepancies and preserve the original lock. The original primary run used four workers and the two repeats used six.

```powershell
foreach ($panel in "historical","transfer") {
    foreach ($batch in 0,1,2) {
        $suffix = @("a","b","c")[$batch]
        $workers = @(4,6,6)[$batch]
        python -m scripts.simulation.evaluate_roster --inputs $inputs --warehouse $warehouse --events $events --panel $panel --workers $workers --batch $batch --output "$root/$panel-$suffix"
        if ($LASTEXITCODE -ne 0) { throw "Evaluation failed" }
    }
    python -m scripts.simulation.audit_roster_results --inputs $inputs --warehouse $warehouse --folder "$root/$panel-a" --repeats "$root/$panel-b" "$root/$panel-c" --output "$root/$panel-audit.json"
}
python -m scripts.simulation.plot_roster --inputs $root --output "$root/feature-effects.png"
```

The plot can also be rebuilt using only `--inputs docs/report/roster-forecast-v4`. For the **41 passing offline tests**, run `python -B -m unittest discover -s tests -p test_roster_forecast.py` and repeat for `test_rotation_features.py`, `test_possession_features.py`, `test_turnover_context.py` and `test_context_knn.py`. We did not run the full repository suite, UI, live latency or cloud checks.

## Before any rollout

Keep the 2011–12 and late-2022 panels closed to tuning alongside 2018–19 and the March–April 2023 v2 test. Reserve a fresh season before another comparison. Check effective sample size, calibration, margin and total coverage by checkpoint, and sensitivity to incomplete games. Verify individual lineups against an independent source with timestamps before modeling substitutions or injury effects. Future serving would need a versioned pregame snapshot and a safe fallback for missing live player data. No current result establishes a trader advantage.

The branch remains local. Unrelated planning and proposal deletions and the user's untracked presentation, report, images and script remain untouched.
