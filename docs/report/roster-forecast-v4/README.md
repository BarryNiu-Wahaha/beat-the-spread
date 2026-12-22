# How much team history should a possession forecast keep?

**Keep the league pool and refresh each team's offense and defense after completed games.** A rolling update beat the frozen [v3 reference](../possession-features-v3/README.md) for the next possession and for the average error of final margin and total in two historical samples. Five additional features improved next-possession forecasts further. We could not establish an extra benefit for the final score.

[Study plan](../../../data/metadata/roster_forecast_v4_protocol.json) · [Frozen choices](../../../data/metadata/roster_forecast_v4_lock.json) · [2011–12 results](historical.json) · [2022 results](transfer.json) · [Run instructions and handoff](../../handoffs/2026-12-16-roster-feature-evaluation.md)

## What improved?

The primary metric asks whether the model assigns probability to the **right combination of points and elapsed time**. It uses five scoring categories (0, 1, 2, 3, 4+) crossed with five duration bands split at 7, 13, 19 and 25 seconds. The 25-class Brier score sums squared probability errors at a possession start. We averaged within each game and then across games. Lower is better.

| Model | 2011–12 historical test, 258 games | Oct–Dec 2022 transfer check, 240 games |
| --- | ---: | ---: |
| v3 with preseason profiles | 0.872034 | 0.879498 |
| Refresh both team profiles | 0.871483 | 0.879310 |
| Refresh plus five features (v4) | **0.870916** | **0.878586** |
| v4 minus v3, paired 95% interval | −0.001118 [−0.001346, −0.000899] | −0.000912 [−0.001067, −0.000750] |

The gains are small, about **0.13% and 0.10%** relative. The historical test covered 47,642 positive-clock starts. The transfer check covered 48,005. Earlier studies had already used the 2022 period for training or descriptive work. It helps check whether the pattern carries to a different era. The older test predates the calendar years used to design parts of v3. Both analyses are retrospective.

## Which features mattered?

The [selector](../../../scripts/simulation/select_roster_features.py) compared seven ways to update team profiles, then ranked [15 candidate effects](single.csv) on the best profile. It tried each once in order. A feature had to lower Brier in **both** development seasons and have a paired 95% interval below zero across games. We locked the choices before evaluating either panel.

The first numeric column shows the [incremental change during selection](forward.csv). The next two compare the complete v4 model with the same model missing just that feature. All three columns show **change in joint Brier × 10,000**. Negative values favor the feature. The estimates have different comparison models and do not add up.

| Feature | Development | 2011–12 | Oct–Dec 2022 |
| --- | ---: | ---: | ---: |
| `clock_detail` · finer time bands in each period's last 45 seconds | −2.58 | −2.78 | −4.94 |
| `quarter` · distinguish Q1, Q2, Q3, Q4 and overtime | −1.10 | −0.89 | −0.83 |
| `previous_duration` · length of the prior possession in this period | −0.83 | −1.31 | −1.18 |
| `late_pressure` · leading, tied or trailing by at most eight in the last 90 seconds of Q4 or overtime | −0.40 | −0.29 | −0.23 |
| `leader_on` · a recent team leader in shot attempts is among the five observed offensive players | −0.25 | −0.44 | −0.08 |

Timing features mostly helped with **duration**. The shot leader signal was less consistent on the joint target. Its unscaled effect in 2022 was −0.000008 [−0.000056, +0.000039]. A separate, exploratory scoring breakdown found a small improvement in **points alone** in both periods. This is a reason to study player information further. It cannot estimate how many points a substitution would cause.

![Separate Brier changes for points and time. Shot leader presence helps the points distribution. The finer period clock and previous possession duration mainly help the duration distribution.](feature-effects.png)

The [historical audit](historical-audit.json) and [transfer audit](transfer-audit.json) score each five-category outcome by summing the 25 probabilities along the other axis. The marginal scores do not sum to the joint score. The chart shows unadjusted intervals for these secondary comparisons.

**What stayed out?** The on-court shares of recent shots and minutes for either side, the opponent's shot leader, the gap in shot shares, shot concentration, both teams' roster continuity and cumulative game pace failed the forward rule. Cumulative pace improved both season means, but its interval included zero. The search leaves interactions between rejected features untested.

## What about trades and roster changes?

The [earlier shooting audit](../possession-features-v3/README.md#how-much-did-the-shooters-change) showed why team ID alone can age poorly. [The update](../../../scripts/simulation/roster_history.py) starts with v3's preseason distribution for each offense and opposing defense. For each, it blends 2,000 units of prior weight with eligible outcomes from that team's completed, accepted games this season. At 500 new possessions, those outcomes carry 20% of that profile. The league retrieval pool and venue profile stay fixed for the season.

- [Seven alternatives](teams.csv) were compared on 624 development games. Replacing each profile with the last ten games or only the current season lost accuracy. A 20-game window was inconclusive. Three rules that also discounted the prior by player turnover improved on frozen profiles, but all trailed the simpler update.
- In a [development-only diagnostic](refresh-controls.json), we kept the number of prior observations per team and substituted either the preseason league mix or the current league mix through the previous day. The two controls scored 0.8732752 and 0.8732747. Using team-specific outcomes scored **0.8729048**. The difference from the current league control was −0.000370 [−0.000463, −0.000277]. This [comparison](../../../scripts/simulation/audit_team_update.py) was added after selection.
- In 2022 the team update alone changed Brier by −0.000006 during the offense's first ten scheduled games and −0.000239 afterward. Both low and high continuity groups improved by about 0.000217. There is little support here for automatically discarding history when the roster changes.

[Player history](../../../scripts/warehouse/prepare_roster_inputs.py) uses the previous ten scheduled games in the same season, with at least three reconciled games for each measure. Continuity sums the smaller of each player's recent and previous-season shares, then averages the available minutes and shot overlaps. The low group falls below 0.60. Unknown continuity has its own group. A game may contribute starts to both groups because the offense changes.

## Does it help the trader's final-score forecast?

We replayed the same 80 games per period for all three models, with **250 paths per forecast**. The four scheduled starts were the Q1 and Q3 openings and the first confirmed starts at or below 6:00 in Q2 and 3:00 in Q4. We scored each forecast distribution against the final outcome using continuous ranked probability score (CRPS), then averaged the margin and total scores in points. Lower is better.

| Scheduled comparisons | 2011–12 | Oct–Dec 2022 |
| --- | ---: | ---: |
| v3 | 6.414 | 6.721 |
| Refresh both team profiles | **6.203** | **6.586** |
| Refresh plus five features | 6.222 | 6.606 |
| Refresh minus v3, paired 95% interval | −0.211 [−0.372, −0.050] | −0.135 [−0.249, −0.025] |
| v4 minus v3 | −0.192 [−0.358, −0.027] | −0.116 [−0.228, −0.005] |
| v4 minus refresh alone | +0.018 [−0.032, +0.067] | +0.020 [−0.036, +0.073] |

The team-only update lowered the average score by **3.3% and 2.0%**. The separate margin and total intervals for v4 versus v3 each included zero, as did the home-win Brier intervals. In 2022, v4's nominal 80% intervals covered the actual margin 88.8% of the time and the total 72.2%. Probability calibration remains open.

We also scored the first in-period start after a possession containing a timeout. The v4 change versus v3 was −0.447 [−0.758, −0.146] and −0.192 [−0.409, +0.024]. Those checkpoints are reported separately. No checkpoint was skipped.

### How sensitive are the results to simulated paths?

The tables above use the original run. Afterward we repeated each forecast twice with different random paths, keeping the games, checkpoints, parameters and scoring rules fixed. We averaged the three scores within each game before resampling games. The repeats help measure simulation noise. They leave the sample at 80 games per period.

| Scheduled CRPS difference, averaged over three runs | 2011–12 | Oct–Dec 2022 |
| --- | ---: | ---: |
| Refresh minus v3 | −0.196 [−0.354, −0.038] | −0.125 [−0.224, −0.027] |
| v4 minus v3 | −0.180 [−0.350, −0.010] | −0.112 [−0.209, −0.018] |
| v4 minus refresh alone | +0.015 [−0.020, +0.050] | +0.012 [−0.020, +0.046] |

For the last comparison, the estimated Monte Carlo standard error of a single run was 0.024 and 0.028 points. Both exceed the observed mean difference. With few repeats, these noise estimates are approximate. The [historical](historical-audit.json) and [transfer](transfer-audit.json) audits retain the individual runs under `simulation_noise`.

## What the simulation can know

[Rotation reconstruction](../../../scripts/warehouse/rotation_features.py) takes a snapshot at the confirmed boundary, ordered by period, game clock and event number. It clears lineups each period. Five players must have been observed without a conflicting substitution. A period opener always has unknown players. Completed-game minutes are computed separately for future games. These reconstructed lineups have no independent official lineup verification.

The [sampler](../../../scripts/simulation/roster_model.py) uses the observed shot leader on the first draw only. Missing information has neutral weight. Later draws use simulated duration, clock, margin, period and timeout state. The sampler does not know future substitutions, injuries or scores. Each season's initial pool uses the preceding three seasons. The study scores complete, audited games, which can differ from games with missing or ambiguous events.

[Extraction checks](audit.json) · [Prepared coverage](coverage.json) · [Checkpoint construction](../../../scripts/simulation/roster_checkpoints.py) · [Evaluation](../../../scripts/simulation/evaluate_roster.py) · [Score audit](../../../scripts/simulation/audit_roster_results.py)

All intervals use 5,000 paired resamples of games. They describe this sample and omit uncertainty from searching many features, refitting the model and dependence between games involving the same teams. No trader override was scored here. Trader Console continues to use its existing engines.
