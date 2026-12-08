# Five-game trader value experiment

Date: 2026-12-07. Status: implemented and completed on user-supplied cluster j-0187249Q34BHS7S3OBZ, Step s-08271222GFE5NVHJZ94X. Fifty checkpoints and all report artifacts read back; 1,080 batch ledgers independently recomputed. The tested primary case showed no positive uplift; see the dated handoff and briefing for actual numbers and assumptions. The user approved five games, an assumed 70% directional judgment accuracy, ten decisions per game and a ten-team-possession forecast horizon. Work stays in the current checkout on a new branch, as requested.

## Intent and evidence boundary

Produce presentation evidence about potential sportsbook value under an explicitly assumed trader skill level. This is a hindsight-assisted sensitivity experiment, not evidence that a real trader achieves 70%, not a causal effect of changing basketball behavior, and not a comparison with actual DraftKings trading. Do not guarantee positive value or call this a rigorous upper bound.

## Approaches

Discussed: perfect-trader scenario, assumed-accuracy scenario, and prospective evaluation of actual trader decisions. The user chose assumed 70% accuracy on five historical games. Actual trader skill and broad out-of-sample profitability are outside this experiment.

## Frozen protocol

- Include the existing demo game 0022201224. Select four more replay-valid accepted 2023 regular-season games with at least 210 audited possessions by SHA-256 ordering of `trader70-v1:<game_id>`, without using winners, margins or forecast results. Local preflight rejected 27 candidates for replay clock/score integrity, before any forecasting. Freeze IDs before simulation. This is a five-game case study with a deliberately included demo game and data-quality filtering, not a representative sample.
- Validate each full replay: accepted audit, unique ordered starts, nonoverlapping clocks, legal teams/durations, possession count and final scores. Require at least 100 home-team possessions; fail explicitly rather than silently replacing a game.
- Ten home-team decision starts, evenly spaced across eligible home starts, each with ten subsequent home possessions available including the current start. The ten home-possession windows do not overlap. Rotate `3pt, 2pt, turnover, ft, pace` twice. Changing one control at a time makes attribution readable.
- Reference is the unchanged engine baseline's expected next-ten-home-possession feature incidence or duration. Observed feature incidence is the fraction of those ten possessions with at least one event, not shot share. Pace uses mean game-clock duration; an increase in pace means shorter duration.
- Hindsight establishes the direction of observed-minus-baseline incidence (baseline-minus-observed duration for pace). Exactly tied signals are unlabelled and cause an explicit failure; do not pretend an abstention was correct.
- A correct judgment uses the hindsight direction; an incorrect judgment reverses it. Multipliers are fixed at 1.2 for up and 1/1.2 for down, active for ten home possessions. This is an implementation choice for this prepared protocol, not a user-selected optimal setting. No tuning to final score or P&L.
- For each game and each of 20 fixed mask seeds, sample exactly seven correct and three incorrect decisions. The resulting 35/50 correctness is imposed, not measured. Masks are sampled without optimizing which calls are wrong.
- Compute baseline and both possible multiplier forecasts once per start; reuse them for all correctness masks. Use matched path seeds, initially 1,000 full remaining-game paths per forecast, four Spark partitions. This offline pilot budget is separate from the unfinished live 10,000-path/deadline target. Report actual budget and Monte Carlo limitations.
- Build a separate empirical model per game using only warehouse games strictly before its date and existing recency/team weights. Do not reuse the demo-specific model for other games. Save model manifests and quality diagnostics.

## Measures and hypothetical money

Report home-win Brier score, final margin and total absolute errors, per game and equally weighted across games. Multiple times in one game are correlated. Mask ranges describe error-placement sensitivity, not confidence intervals and not Monte Carlo uncertainty.

For a moneyline-only ledger including overtime, compare hypothetical baseline-based pricing with hypothetical scenario-based pricing; neither is an observed DraftKings quote. New bets arrive after each checkpoint forecast, with no latency in the base case. Total handle per game is divided by ten: do not count full-game handle at every checkpoint. Existing bets are never repriced.

Use decimal odds `(1 - theoretical_hold) / clipped_probability`, with theoretical_hold=0.045 and probability clipped to [0.05, 0.95]. Record clipping. The clip exceeds the hold so even favorite decimal odds stay above one. Nominal overround is `1/(1-hold)-1`, distinct from realized hold. Test game handle $25k/$100k/$500k, home stake fractions 0.3/0.5/0.7, and scenario volume retention 0.75/1.0. Retention is an imposed customer-response assumption; stakes are split by the same fraction under both strategies. The same actual winner settles both ledgers. Report received stakes, gross payouts including principal, profit, actual hold and differences. No self-evaluation of expected profit using the trader's own probability as truth.

Evaluate total incremental cost $50/$250/$1,000 for the entire five-game batch, explicitly hypothetical, separately from any measured AWS bill or initial development investment. ROI=(incremental gross profit - incremental cost)/incremental cost. Report break-even cost and losses as well as gains. Do not annualize five games as demonstrated ROI.

## Deliverables and execution boundary

Versioned configuration, tested pure-Python evaluation functions, a finite Spark batch job, a dry-run-first EMR submission command, per-start evidence, per-game metrics, ledger CSV, JSON summary and a presentation-readable report in a new S3 run prefix. The submitter must reject active Steps rather than queue behind a permanent monitor, use CONTINUE on failure, and never create/terminate a cluster or modify the existing dashboard Bridge. Local preparation makes no cloud calls. EMR execution needs the user's supplied cluster ID; this experiment does not resume the paused 1x acceptance run.
