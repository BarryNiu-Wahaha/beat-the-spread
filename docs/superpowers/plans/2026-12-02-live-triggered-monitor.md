# Live-triggered game monitor implementation plan

> **Status:** superseded draft; do not execute as written. The user's later confirmed requirements, EMR Spark execution, accepted+partial history, and 80%/1,000 fallback rule are in `docs/handoffs/2026-12-02-game-monitor-simpy.md`. A revised implementation plan is required before coding.

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task by task. Steps use checkbox syntax for tracking.

**Goal:** Prepare the full eligible historical possession pool once, then run 10,000 complete remaining-game paths when each confirmed replay possession arrives; show only results for that state.

**Architecture:** S3 preparation writes replay facts and every accepted, valid, pregame historical possession to local Parquet. On page launch, a persistent process pool loads that model once per worker. The monitor submits path batches for the newly confirmed state, merges distributions, and discards stale results when playback advances. Research remains separate; the combined monitor/simulator visual layout follows after the trigger works.

**Tech Stack:** Python, PyArrow, SimPy, `concurrent.futures`, Streamlit, standard-library unittest.

**Spec:** User decisions on 2026-12-02 recorded in `docs/handoffs/2026-12-02-game-monitor-simpy.md` and `AGENTS.md`.

## Global constraints

- Do not query RDS, S3, or scan 13.6m raw events on each possession.
- For historical replay, exclude games on or after the replay date and rejected/invalid warehouse rows.
- A 10,000-path result belongs to exactly one confirmed start, model version, seed, and historical snapshot.
- The page must stay responsive while computation runs; never display an old result as the current result.
- Do not launch EMR or run full real-game simulation during implementation verification.

## Review focus

- New possession arrives while old jobs run: old result is not displayed for the new state.
- Replay is restarted or stepped backward: request key changes and result ownership remains clear.
- A worker fails: show an error for that state without inventing a probability.
- History snapshot is incomplete: reject it before starting worker processes.
- Uneven batch sizes: merged result has exactly 10,000 paths and exact histogram totals.

### Task 1: Full historical snapshot without baseline outputs

**Files:** `scripts/warehouse/prepare_game_monitor.py`, `tests/test_game_monitor_data.py`.

- [ ] Add a failing test that default preparation retains every eligible pregame possession and writes no `baselines.json`.
- [ ] Remove the default reservoir cap and baseline-precompute call; keep an explicit optional cap only for offline fixtures/diagnostics, marked nonproduction.
- [ ] Run the focused snapshot tests and verify the manifest records the complete eligible count.

### Task 2: Exact batch summaries

**Files:** `scripts/warehouse/game_simulation.py`, `tests/test_game_simulation.py`.

- [ ] Add a failing test that merging two deterministic path batches preserves run counts, histogram totals, means, and quantiles.
- [ ] Add an optional raw-outcome return for worker batches and a reducer that builds one exact 10,000-path result.
- [ ] Run the focused simulation tests.

### Task 3: Latest-state parallel runner

**Files:** Create `scripts/warehouse/game_monitor_jobs.py`; test `tests/test_game_monitor_jobs.py`.

- [ ] Add tests for submission only on state change, stale-result suppression, failure reporting, and 10,000-path batch partitioning.
- [ ] Implement a persistent process pool whose workers load the prepared model once and receive only small state/seed arguments; cancel queued stale work.
- [ ] Run runner tests using tiny fixtures, without a real-game run.

### Task 4: Monitor trigger and distribution UI

**Files:** `scripts/warehouse/game_dashboard.py`, `tests/test_game_dashboard.py`, `README.md`, `AGENTS.md`, current handoff.

- [ ] Add a failing AppTest showing that a new confirmed start submits a prediction and labels it pending until the matching 10,000-path result arrives.
- [ ] Remove `baselines.json` loading and display the current state's online margin/total distributions, sample count, run count, and latency.
- [ ] Run full offline tests, syntax and diff checks; update documentation with tested behavior and unmeasured live latency.
