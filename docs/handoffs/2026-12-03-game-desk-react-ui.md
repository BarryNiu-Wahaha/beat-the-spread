# React Game Desk and Python API handoff (2026-12-03)

## Decision and branch

The user chose React plus a Python API for a compact financial-style interface. The two top-level views are **Game Desk** (Game Monitoring and What-if Simulator together) and **Research & Review**. The layout uses restrained Apple-style typography and controls with Bloomberg-like information density. On a 1366×768 or 1280×720 laptop viewport, the two main views fit without page-level vertical scrolling; research results may scroll inside their panel. Work is on `feature/compact-game-monitor-ui`, created from `main` at `d9ccfa9`. Do not merge this branch into `main` without a new request.

## Implementation

- `web/game-desk/` is a Vite/React application. It displays the 223-possession replay, five Trader weights, effective horizon, hypothetical spread, baseline/scenario metrics, two outcome distributions, and achieved rates. A confirmed replay start requests a fresh forecast. Results are tied to their request and state, so a late reply cannot overwrite a newer view.
- `scripts/game_monitor/web_api.py` serves the React build and a localhost JSON API. It loads the accepted replay and reads the active Bridge from `.local/emr-monitor-replay/bridge.txt` at process start. AWS and OpenAI credentials remain on the Python side. `forecast_request.py` shares request construction with the older Streamlit page.
- Research search reuses the local corpus/Qdrant retrieval code. Search is separate from the explicit cited-answer action; the latter calls OpenAI and needs `OPENAI_API_KEY`. Opening a complete source document needs Atlas access. Neither provider flow was revalidated by this UI change.
- The old Streamlit page remains available as a fallback; the new React app is the current UI direction. The full 1× replay deadline gate remains outstanding.

## New manually created EMR cluster

The user supplied cluster `j-03172153MM2UXTDHI6J4`. It was observed `WAITING` with Spark, `AutoTerminate=false`, and an idle policy of 90,000 seconds. On the UI branch, `run_emr_monitor.py` submitted Step `s-0246754GDM2ZY5VCVHT` using unchanged engine/service source `s3://draftkings-datalake/nba-sim/jobs/emr-online-monitor-source-72d874a75d56c05b` and a fresh Bridge:

```text
s3://draftkings-datalake/nba-sim/simulation/monitor/0022201224/session-20261204-022722-52b6b353
```

The automation rebuilt the local accepted 223-possession replay and received a real `ready` response with **500 baseline + 500 scenario paths**. Service computation took 14.77 seconds; local request round trip took 84.55 seconds including new Step startup and model loading. The receipt is in `.local/emr-monitor-replay/session.json`, and `bridge.txt` was updated. These are single observations, not a timing guarantee. The cluster and Step were left running for manual testing and continue to incur normal EMR cost.

## Run locally

From the repository root after the EMR Step is ready:

```powershell
npm --prefix web/game-desk install
npm --prefix web/game-desk run build
& 'D:/Miniconda3/envs/msba/python.exe' scripts/game_monitor/web_api.py --port 8600 --aws-profile 699092321599_msba-699092321599-student-role
```

Open `http://127.0.0.1:8600`. The API currently runs as a hidden local process on port 8600. Restart it after a Bridge change; rebuilding React assets alone does not require an API restart. The existing `run_emr_monitor.py --check-existing` command verifies the same active Step without submitting another. See [automation handoff](2026-12-03-emr-monitor-automation-and-retest.md).

## Verification and remaining limits

- `D:/Miniconda3/envs/msba/python.exe -m unittest discover -s tests -q`: 80 tests, 79 passed and 1 skipped (local Java unavailable).
- `npm --prefix web/game-desk run build`: passed.
- Browser smoke: both views fit 1366×768 and 1280×720 without page scrolling. A live browser baseline at the opening state showed 500 paths, four outcome metrics, and two distributions. Changing the 3PT weight from 1.00 to 1.25 and clicking **Run comparison** returned 500 baseline + 500 Trader paths, visibly different curves and achieved rates. In that one run, displayed home win chance changed from 57.2% baseline to 59.6% scenario; this is Monte Carlo output, not a causal estimate. At the user's request, each horizontal chart axis now shows eight evenly spaced, legible labels without point markers; the final live screenshot was inspected for overlap.
- The running localhost Research API returned five real keyword hits for `injury report`. This retrieval does not call OpenAI.
- No full 1× 178/222 deadline acceptance, comparative latency benchmark, live OpenAI answer, or live Atlas document readback was performed for this UI branch.
