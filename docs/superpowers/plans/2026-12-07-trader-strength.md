# Trader strength reuse implementation plan

> **For agentic workers:** Execute inline with superpowers:executing-plans. User has approved the concrete strength sweep and supplied a cluster; do not ask for a second approval of the same scope.

**Goal:** Compute only 1.5/1.8/2.0 forecasts and compare against saved 1.2/baseline under 70% and 80% imposed judgment accuracy.

**Architecture:** Extend pure report helpers to support eight correct calls without changing seven-call results. Add a finite reuse driver and configure the existing dry-run-first submitter to package it. Load source evidence/models once, batch six variants per start, produce all comparison reports, independently verify source reuse and results.

**Tech stack:** Existing Python/PySpark/boto3/unittest, no new dependencies.

**Spec:** ../specs/2026-12-07-trader-strength-design.md

## Global constraints and review focus

No rerun of 1.2 or baseline, no history rebuild; same ten starts/game, seeds and budgets; 300 new forecasts x 1,000 paths. Preserve old seven-call masks and make eight-call masks nested. Source evidence must be complete/unique and match source manifests/configuration; no cross-game cache identity reuse. Do not confuse 70%/80% skill assumptions with measured accuracy or use more handle at more checkpoints. Preserve both gains and losses. No publishing or cluster termination.

## Task 1 — paired masks and source reuse validation

Files: `trader_value.py`, new `trader_strength.py`, `tests/test_trader_strength.py`.
- [x] Write and observe failing tests for nested 80% masks, unchanged 70% behavior, complete source validation, changed seed/path refusal and no baseline/1.2 forecast calls.
- [x] Implement minimal pure helpers; verify targeted tests and old trader tests pass.

## Task 2 — finite sweep job and submission

Files: new `emr_trader_strength.py`, `run_trader_validation.py`, frozen strength config, tests.
- [x] Test dry-run counts/packaging and batched variant forecast completeness before implementation.
- [x] Implement one Spark job per decision, reused model loading and all eight report groups. Package only required source files and enforce engine checksum provenance.
- [x] Run offline suite/compile/dry-run; obtain final independent review; submit one Step to the supplied cluster after validating it has no active Steps.

## Task 3 — monitor and report

- [x] Follow Step to completion; download outputs; verify 300 new forecast counts, unchanged baseline/1.2, source model cutoffs and paired accuracy masks; independently recompute all ledgers.
- [x] Publish local numeric report and update handoff/AGENTS with actual status/results. No git commit/push.

## Ledger

New cluster readback WAITING, Spark 3.5.8, AutoTerminate=false, initially no Steps. Source run 20261207T203114Z-af1e9658 is complete. Continue current branch feature/trader-validation-70, preserve unrelated thumbnail and prior uncommitted changes. User last confirmed ten starts/game.

Task 1 complete: observed missing-module RED, then seven new strength tests and 25 trader tests GREEN. Actual source evidence validated; all old1.2/70% masks and 1,080 ROI rows reproduce unchanged. Eight-call masks repair exactly one original error.

Task 2 complete locally: full suite106 tests,105 pass/1 Java skip; py_compile and diff checks pass. Independent final reviewer found no fixed-config blocker. Six-variant Spark partition sampling matches separate seeded paths on fixture. Dry-run shows300 new forecasts/300,000 paths and no build-model script. Submitted once at22:31:01Z as s-07050781YNQ8C1GBJ2T1, run20261207T223057Z-10b1e20e. Actual cloud completion and Task3 remain pending.

Task3 complete: Step COMPLETED22:44:40Z,50 nodes/300,000 newpaths. All eight reports downloaded,8640 batch/14400 game ledgers and1600 scoring rows independently matched. Source1.2 evidence and baseline/labels/seeds/windows unchanged; original70%ROI reproduced. Numeric HTML and handoff updated. User clarified primary contrast is automatic1.0 vs Trader-adjusted1.5/1.8/2.0; old1.2 retained only as historical supplement. Assumed80%/weight1.5 mean incremental gross+$1461.22 under the fixed hypothetical ledger, but range -$4964.39 to+$5634.64 crosses zero. Forecast score changes small/inconsistent; no stable investment claim. History retrieval weighting unchanged.
