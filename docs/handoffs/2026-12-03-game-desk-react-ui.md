# React Game Desk and Python API handoff (2026-12-03)

## Manual rerun in PowerShell

The app runs on this laptop at <http://127.0.0.1:8600>. **Order matters:** first make sure the EMR service is ready, then start the local `web_api.py` command below. `run_emr_monitor.py` finishes and returns the PowerShell prompt; `web_api.py` keeps running and occupies its window. Open a second PowerShell window for any later commands. Press `Ctrl+C` only when you want to stop the local page.

```powershell
cd D:\Downloads\BIG_DATA\Project
git switch main
aws sts get-caller-identity --profile 699092321599_msba-699092321599-student-role --region us-east-1
npm --prefix web/game-desk ci
npm --prefix web/game-desk run build
& 'D:/Miniconda3/envs/msba/python.exe' scripts/game_monitor/web_api.py --port 8600 --aws-profile 699092321599_msba-699092321599-student-role
```

Run `npm ci` only the first time or after dependencies change; run `npm run build` after frontend changes. If AWS reports an expired session, run `aws sso login --profile 699092321599_msba-699092321599-student-role` and repeat the identity check. The current EMR service Step must still be `RUNNING` for forecasts. If port 8600 is already in use after a cluster change, stop the old `web_api.py` process before starting it again: it keeps the Bridge address it read at startup. Opening the old page can show a configured Bridge while forecasts go to the previous session.

If that EMR cluster was terminated, manually create a new EMR cluster with Spark and keep it alive. Wait for `WAITING`, then run this **once** with the new cluster ID before starting the local page:

```powershell
& 'D:/Miniconda3/envs/msba/python.exe' scripts/game_monitor/run_emr_monitor.py --cluster-id j-NEW-CLUSTER-ID --aws-profile 699092321599_msba-699092321599-student-role
```

The command submits the service, checks a real 500+500 forecast and saves the new Bridge to `.local/emr-monitor-replay/bridge.txt`. If a local page was already open, stop its Python process and start `web_api.py` again so it reads the new Bridge. The saved S3 model and warehouse do not need rebuilding. `OPENAI_API_KEY` enables RAG answer generation; the key must have `api.responses.write` permission. A newly saved Windows user key was verified with one real answer call on 2026-12-03. Research search itself does not need that key.

**2026-12-04 manual rerun:** cluster `j-030615010OT5WF25Q4WK`, Step `s-05918833HGHU65TI3CZZ`, and a new Bridge passed the 500+500 smoke check. The page initially used an old hidden API process on port 8600, which still pointed at the prior Bridge. After that process was restarted, the live browser rendered 500 baseline paths and 500 Trader paths. No new EMR Step was needed for the local restart.

**2026-12-04 new cluster run:** the user-created `j-016646326ZM7OEXXH271` initially remained `STARTING` while Spark software configured; all three instances were running, `AutoTerminate=false`, and idle timeout was 90,000 seconds. After it reached `WAITING`, `run_emr_monitor.py` submitted only Step `s-0197814201CV76WATOWQ` and verified 500 baseline + 500 Trader paths. Service computation was 8.49 seconds; the first local round trip was 83.48 seconds including startup. The new Bridge is `s3://draftkings-datalake/nba-sim/simulation/monitor/0022201224/session-20261204-143925-ce430f8a`. The old local API process was replaced with PID 49236 to read this Bridge; a live browser test rendered both distributions and both views at 1366×768 and 1280×720. The Step and local API were left running for the user.

## Decision and branch

The user chose React plus a Python API for a compact financial-style interface. The two top-level views are **Game Desk** (Game Monitoring and What-if Simulator together) and **Research & Review**. The layout uses restrained Apple-style typography and controls with Bloomberg-like information density. On a 1366×768 or 1280×720 laptop viewport, the two main views fit without page-level vertical scrolling; research results may scroll inside their panel. This work began on `feature/compact-game-monitor-ui` at `d9ccfa9` and was merged into `main` at the user's request on 2026-12-03. The feature branch remains for history.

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

Use the [manual rerun commands](#manual-rerun-in-powershell) above. The API currently runs as a hidden local process on port 8600. The existing `run_emr_monitor.py --check-existing` command verifies the same active Step without submitting another. See [automation handoff](2026-12-03-emr-monitor-automation-and-retest.md).

## Verification and remaining limits

- `D:/Miniconda3/envs/msba/python.exe -m unittest discover -s tests -q`: 80 tests, 79 passed and 1 skipped (local Java unavailable).
- `npm --prefix web/game-desk run build`: passed.
- Browser smoke: both views fit 1366×768 and 1280×720 without page scrolling. A live browser baseline at the opening state showed 500 paths, four outcome metrics, and two distributions. Changing the 3PT weight from 1.00 to 1.25 and clicking **Run comparison** returned 500 baseline + 500 Trader paths, visibly different curves and achieved rates. In that one run, displayed home win chance changed from 57.2% baseline to 59.6% scenario; this is Monte Carlo output, not a causal estimate. At the user's request, each horizontal chart axis now shows eight evenly spaced, legible labels without point markers; the final live screenshot was inspected for overlap.
- The running localhost Research API returned five real keyword hits for `injury report`. This retrieval does not call OpenAI.
- No full 1× 178/222 deadline acceptance, comparative latency benchmark, live OpenAI answer, or live Atlas document readback was performed for this UI branch.
