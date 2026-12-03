# EMR Online Game Monitor Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task by task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Use the existing S3 possession warehouse without a 100,000-row cap, and run a fresh distributed remaining-game Monte Carlo when each confirmed possession arrives.

**Architecture:** A PySpark preparation job reads the accepted and retained partial possessions before the replay date and writes a compact, versioned weighted joint empirical model to a new S3 prefix. A long-lived Spark application loads that model once, distributes baseline and active-scenario path batches across executors, and returns final-margin/total histograms for the current state only. A Streamlit adapter sends each confirmed state and refuses stale results. No EMR resource is launched during script implementation.

**Tech Stack:** Python 3, PySpark 3.5, SimPy replay feed, Streamlit, standard-library unittest.

**Spec:** `docs/handoffs/2026-12-02-game-monitor-simpy.md` section “已确认的下一版设计与验收”.

## Global constraints

- Read the pinned existing `fact_possession`, `dim_game`, and `game_audit` Parquet tables; do not rebuild RDS ETL or write into the warehouse source.
- Include retained `partial` and `accepted` possessions before the replay date, with no random reservoir cap. Exclude invalid individual rows and `period_end` examples from in-period sampling.
- Keep baseline game weight: three-year recency half-life, 0.1 recency floor, ×1.5 per shared replay team. Apply Trader's five feature multipliers on top.
- A simulation path starts from a confirmed state and advances possession by possession to the final score. Target 10,000 paths per side; configuration may fall back to 1,000 per side only after EMR latency evidence.
- Acceptance: at least 178 of 222 evaluable replay starts finish before the next start; late results are discarded. Show actual path count, state index, model version, seed, and timing.
- Do not launch EMR, request new cloud resources, or run a real-game simulation in the script-writing stage.

## Review focus

- Partial-game kept facts contribute without accepting isolated invalid rows.
- Same-day and future games cannot enter a historical replay model.
- Aggregating identical outcome tuples preserves their weighted mass and paired points/duration/features.
- Baseline and scenario batches merge to exact requested counts and distinct labeled distributions.
- A late or failed result never appears under a newer possession.

### Task 1: Full-history Spark model builder

**Files:** Create `scripts/warehouse/build_emr_simulation_model.py`; test `tests/test_emr_simulation_model.py`.

- [ ] Write failing offline fixture tests for accepted+partial inclusion, date cutoff, quality filters, game weights, and no 100,000 cap.
- [ ] Implement Spark transforms from the existing warehouse to versioned, aggregated conditional outcome pools with `sample_count`, `base_mass`, and `base_mass_sq`.
- [ ] Verify input/output counts and schema with a tiny local fixture; no S3 write in tests.

### Task 2: Distributed path runner

**Files:** Create `scripts/warehouse/emr_simulation_engine.py`; test `tests/test_emr_simulation_engine.py`.

- [ ] Write failing tests for conditional fallback, feature weighting, full-path clock/score updates, reproducibility, exact 10,000-path batch partitioning, and histogram merging.
- [ ] Implement a broadcast-friendly compact model and Spark `mapPartitions` batch executor; a path remains sequential, paths run independently.
- [ ] Verify small local Spark fixtures and report latency only when a real cluster is later available.

### Task 3: Trigger protocol and dashboard result ownership

**Files:** Create `scripts/warehouse/emr_monitor_service.py`; modify `scripts/warehouse/game_dashboard.py`; test `tests/test_emr_monitor_service.py`, `tests/test_game_dashboard.py`.

- [x] Write failing tests for one new request per confirmed state, replay-only preparation, pending/failed/stale response handling, and baseline/scenario plot labels.
- [x] Implement a long-lived EMR Spark application with a private request protocol, and make the dashboard request and poll the current state only.
- [x] Verify with tiny fake service fixtures; do not start EMR or run the 223-state real replay now.

### Task 4: Documentation and review

**Files:** `README.md`, `AGENTS.md`, `docs/handoffs/2026-12-02-game-monitor-simpy.md`, `scripts/README.md`.

- [x] Document the preparation command, runtime command, private connectivity, version checks, and honest unmeasured latency.
- [x] Write a 1x replay timing harness that checks the next-start deadline and 178/222 gate without running it yet.
- [x] Run focused/full offline tests, compile checks, `git diff --check`, and a fresh code review. Record what is implemented versus awaiting EMR validation.
