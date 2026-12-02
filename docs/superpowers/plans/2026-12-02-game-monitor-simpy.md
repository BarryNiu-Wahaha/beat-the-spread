# SimPy Game Monitor Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Replay a verified S3 warehouse game as a mock live feed and compare baseline versus five-weight what-if forecasts from a confirmed possession start.

**Architecture:** A preparation script reads a pinned S3 batch once and stores validated local artifacts. A pure Python simulation module uses SimPy for replay and sampled remaining-game paths. A Streamlit app holds the shared replay state and renders Monitor, Simulator, and retrospective Research pages.

**Tech Stack:** Python 3, SimPy, PyArrow, Streamlit, standard-library unittest, existing AWS credentials.

**Spec:** `docs/superpowers/specs/2026-12-02-game-monitor-simpy-design.md`

## Global Constraints

- Use `s3://draftkings-datalake/nba-sim/warehouse/regular-season/regular-20261129-mx2nzjyg/`; read only.
- Demonstration game `0022201224` (2023-04-09), audit `accepted`, 223 ordered possessions, Dallas 117 and San Antonio 138.
- Cache generated data in ignored `.local/game-monitor/`; never pull full warehouse on each UI interaction.
- Samples for forecasts must have `game_date < 2023-04-09`; preserve each possession's points, duration, and five features together.
- Label observed replay, experimental forecasts, hypothetical spread, and retrospective RAG distinctly.
- Keep the code modular and use unittest; no cloud write in tests.

## Review Focus

- A missing or rejected audit row must block the selected game, not quietly choose another.
- Mixed zero-duration and end-of-period possessions must preserve order and prevent late points.
- A selected game or future game must never enter the historical sampling pool.
- Neutral weights must give the same result as baseline under the same seed.
- Session navigation must preserve the selected possession and scenario settings.

---

### Task 1: Validated warehouse snapshot

**Files:** Create `scripts/warehouse/prepare_game_monitor.py`; test `tests/test_game_monitor_data.py`; modify `requirements.txt`.

**Interfaces:** `prepare_snapshot(source: str, destination: Path, game_id: str) -> dict` reads local or S3 Parquet and writes `game.json`, `replay.json`, `samples.parquet`, `manifest.json`. `load_snapshot(directory: Path) -> tuple[dict, list[dict], list[dict]]` validates cache metadata for the app.

- [ ] Write a failing test with small Parquet fixtures: accepted game loads in order, rejected game raises, and future/same-day sample games are excluded.
- [ ] Run `python -m unittest tests.test_game_monitor_data -v` and confirm expected failure.
- [ ] Implement the read-only snapshot preparation, provenance, validation, and cache loader.
- [ ] Run the focused test and the full unittest suite; record results.

### Task 2: SimPy replay and Monte Carlo engine

**Files:** Create `scripts/warehouse/game_simulation.py`; test `tests/test_game_simulation.py`.

**Interfaces:** `replay_states(game: dict, possessions: list[dict]) -> list[dict]`; `simulate_remaining(state: dict, samples: list[dict], weights: dict, team_id: int, seed: int, runs: int, spread: float) -> dict`.

- [ ] Write failing tests for exact replay score/clock/order, neutral deterministic forecasts, weight effects, and end-of-period score cutoff.
- [ ] Run `python -m unittest tests.test_game_simulation -v` and confirm expected failure.
- [ ] Implement SimPy event scheduling, empirical conditional sampling with fallback, paired feature weighting, and summary statistics.
- [ ] Run focused and full tests; record results.

### Task 3: Shared Streamlit monitor and simulator

**Files:** Create `scripts/warehouse/game_dashboard.py`; test `tests/test_game_dashboard.py`; modify `scripts/README.md`.

**Interfaces:** `render_monitor()` and `render_simulator()` consume `st.session_state` game, replay index, and scenario. `main()` loads validated cache and routes pages.

- [ ] Write a failing AppTest for replay state display, navigation state preservation, simulator controls, and baseline/scenario output labels.
- [ ] Run `python -m unittest tests.test_game_dashboard -v` and confirm expected failure.
- [ ] Build the Streamlit pages and attach existing Research entry with retrospective label.
- [ ] Run focused and full tests; record results.

### Task 4: Real snapshot and acceptance

**Files:** Modify `README.md`, `AGENTS.md`, `docs/handoffs/2026-12-02-game-monitor-simpy.md` and current handoff index; no new behavior test.

- [ ] Run snapshot preparation against the pinned S3 batch and inspect selected game, sample dates, and source/version metadata.
- [ ] Precompute baseline forecasts for confirmed possession starts and inspect first, middle, and terminal states.
- [ ] Run Streamlit AppTest and a local browser smoke test where available; verify final replay 117–138 and sample case reproducibility.
- [ ] Document exact commands, verification evidence, limitations, and next step in README and handoff; update `AGENTS.md`.
- [ ] Run full unittest suite and `git diff --check` before claiming completion.
