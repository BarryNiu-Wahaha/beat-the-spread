# Trader Value Validation Implementation Plan

> **For agentic workers:** Use superpowers:executing-plans for inline implementation. The user authorized local preparation in the current directory on a new branch. Do not submit to EMR until a new cluster ID is supplied.

**Goal:** Prepare a reproducible five-game experiment under an imposed 70% trader judgment accuracy.

**Architecture:** Pure evaluation functions produce replay decisions, accuracy masks, forecast scores and hypothetical ledgers. A finite Spark driver reuses existing pregame model aggregation and path sampling. A dry-run-first local submitter packages immutable sources and configuration for one EMR Step.

**Tech Stack:** Python, unittest, existing PySpark simulation, boto3, JSON/CSV/Markdown.

**Spec:** ../specs/2026-12-07-trader-value-validation-design.md

## Global Constraints

Five games; ten starts/game; ten home possessions/horizon; seven correct calls/game/mask; twenty masks; one control per start; fixed 1.2 reciprocal multipliers; strictly pregame model input; actual path budget visible. No cloud execution during preparation, no raw-data changes, no changes to monitor/Bridge, no commits/pushes without instruction.

## Review Focus

Future observations must never enter baseline model preparation; direction is explicitly hindsight-assisted. Wrong calls must be reversed, not dropped. Handle is divided over starts, not multiplied by ten. Decimal payouts include principal. Cost belongs to all five games, not each start. Error masks are not independent-game samples or confidence intervals. Rejected game or tied signal must fail explicitly.

### Task 1: Freeze protocol and pure evaluation

**Files:** Create `scripts/simulation/trader_value.py`, `tests/test_trader_value.py`, `data/metadata/trader_validation_70.json`.

**Interfaces:** `decision_states(game, replay, audit_count)` yields ten states/windows; `judgment_direction(feature, observed, baseline)` yields -1/+1; `correctness_masks(seed, repeats)` yields reproducible sets of seven correct indices; `forecast_metrics(summary, game)` returns errors; `settle_market(probability, handle, home_share, home_won, hold)` returns odds, stakes, payouts and P&L; `build_report(config, evidence)` produces metrics and ledger tables.

- [x] Write meaningful unittest cases for replay integrity, ten nonoverlapping windows, exact correctness, pace direction, paired ledger settlement and pricing boundaries.
- [x] Run the new test file; verify failure due to missing implementation.
- [x] Implement pure functions and freeze the four hash-selected games alongside the demo.
- [x] Run the targeted tests and a fixture-based report; verify no actual performance is claimed.

### Task 2: Prepare finite EMR batch and dry-run submitter

**Files:** Create `scripts/simulation/emr_trader_validation.py`, `scripts/simulation/run_trader_validation.py`, `tests/test_run_trader_validation.py`.

**Interfaces:** Driver consumes the frozen S3 config and writes unique-run artifacts. Submitter builds `spark-submit` arguments and defaults to displaying a plan with no AWS calls; explicit `--submit --cluster-id` validates the cluster, refuses active Steps, uploads immutable source/config and submits once.

- [x] Write and run failing tests for dry-run isolation, Step arguments, failed-cluster/active-Step handling and output safety.
- [x] Implement model-per-game preparation with existing `prepare_historical_rows` and `aggregate_pools`; read validated replay; generate three forecasts/start; persist diagnostics and report.
- [x] Implement dry-run-first packaging and local receipt. Do not run it with `--submit` during preparation.
- [x] Run tests, CLI dry-run, compile checks and the repository offline suite.

### Task 3: Record runbook and evidence

**Files:** Create `docs/handoffs/2026-12-07-trader-value-validation.md`; update `AGENTS.md` entry/date.

- [x] Document exact dry-run/submit/retrieval commands and metric interpretation.
- [x] Record measured offline test outcomes and explicit cloud-not-run status, then update after the user supplied a cluster and actual execution completed.
- [x] Review data leakage, accounting, mask sampling and submission safety; run `git diff --check`.

## Progress

Local branch `feature/trader-validation-70`. Existing unrelated thumbnail preserved. Implementation occurs inline; no commits or pushes in this task.

Task 1 complete: meaningful missing-module RED then 11 pure evaluation tests GREEN. Local preflight rebuilt all five complete replays and rejected 27 hash-ordered candidates for clock/score integrity before any forecasting. Fixed config and selection audit saved.

Task 2 complete: submitter missing-module RED then 7 safety/orchestration tests GREEN. Full suite 99 tests, 98 passed/1 local-Java skip; py_compile passed. Default CLI dry-run performed without AWS. Independent review found horizon statistics needed their own limit; regression first failed with unsupported keyword, then passed after adding optional diagnostic_possessions while preserving default monitor statistics and full-game scores.

Task 3 local runbook and AGENTS entry prepared. User supplied j-0187249Q34BHS7S3OBZ, authorizing execution. Cluster readback WAITING/Spark 3.5.8/no active Steps/AutoTerminate=false. One batch submitted 2026-12-07T20:31:18Z as s-08271222GFE5NVHJZ94X, run 20261207T203114Z-af1e9658; monitoring and final evidence capture remain in progress.

Task 3 complete: Step COMPLETED at 2026-12-07T21:03:33Z, all 50 checkpoints and 150,000 paths saved. Reports downloaded; all pregame cutoffs and masks checked; 1,080 batch ledgers independently recomputed and matched, with 1,800 per-game ledgers available. Presentation HTML, numeric handoff and AGENTS updated. Primary case mean incremental gross P&L -$132.37 and conditional ROI -152.9% with hypothetical $250 batch cost; no demonstrated uplift. No tuning/rerun or publication was performed. Cluster retained.

Final read-only cluster observation: TERMINATED at 21:09:17Z with USER_REQUEST, after Step completion. This code/agent did not terminate the cluster; caller not audited. All artifacts remain local and in S3.

Ruling: use probability clip 0.05 rather than initial 0.02 sketch, since proportional hold 0.045 otherwise produces untradeable decimal odds below one for favorites. Ruling: perform replay integrity filtering before freezing final IDs; accepted warehouse status alone is insufficient for score-perfect ordered replay. Ruling: no commits/pushes because user requested preparation/execution, not publication.
