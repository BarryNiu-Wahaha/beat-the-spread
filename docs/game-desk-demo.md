# Trader Console replay guide

[Back to the walkthrough](../README.md) · [Recorded comparison](dashboard_previews/game-desk-replay.png) · [Prior browser run](handoffs/2026-12-03-game-desk-react-ui.md#verification-and-remaining-limits)

**For reviewers**, the screenshot and [video](https://youtu.be/AG9GakbZD-4) show the workflow without cloud access. A clone contains the source and frontend lockfile. The replay cache, S3 warehouse and model are private.

**For maintainers**, these PowerShell instructions consolidate the December pilot and current entry points. They were not rerun during the portfolio closeout. No historical cluster ID or session address should be assumed active.

## 1. Prepare the local build

From the repository root, use an activated Python environment with pip, Git, Node.js and npm. The [lockfile](../web/game-desk/package-lock.json) includes packages requiring Node `^20.19.0 || >=22.12.0`. The [Python requirements](../requirements.txt) are unpinned. The original workstation used a Conda environment named `msba`.

```powershell
python -m pip install -r requirements.txt
npm --prefix web/game-desk ci
npm --prefix web/game-desk run build
```

The build produces `web/game-desk/dist`. The [Python server](../scripts/game_monitor/web_api.py) serves that directory and the API together. It also needs an accepted replay snapshot at startup. The build alone cannot supply game data.

## Local context KNN

This branch offers an offline forecasting option for the existing Trader Console. It needs a private warehouse copy for preparation. The original EMR workflow follows below. Choose one engine for a session.

Use the Python environment described in the [experiment handoff](handoffs/2026-12-15-context-knn-study.md). Set `$Warehouse` to the local directory containing `dim_game`, `game_audit`, `fact_possession` and `dim_team` from the November 29 batch. Run the frontend build in step 1. These commands create a separate replay cache and model directory without changing the EMR session.

```powershell
$Warehouse = '.local/s3-backup/nba-sim/warehouse/regular-season/regular-20261129-mx2nzjyg'
python scripts/game_monitor/prepare_game_monitor.py --source $Warehouse --replay-only --destination .local/context-replay
python -m scripts.simulation.context_artifact --warehouse $Warehouse --output .local/context-v2-model
python scripts/game_monitor/web_api.py --cache .local/context-replay --context-model .local/context-v2-model --port 8600
```

The exporter requires a new directory and checks the training fingerprint. Once prepared, run just the final command. Alternatively use `--context-warehouse $Warehouse` in place of `--context-model .local/context-v2-model` to rebuild the index in memory. Both options bypass the bridge environment variable and file. Confirm **LOCAL KNN** and `context_knn_v2` on the page. The same five controls and team-possession horizons apply. The model can also serve as-of dates after the cutoff, but it remains frozen at January 1, 2023. Intelligence Hub retains its separate data and provider requirements.

In the local forecast panel, hover over the possession start to inspect the number of historical rows and how many groups match the previous event. These counts describe the current query. The **Achieved rates** denominator counts simulated possessions of the adjusted offense across paths. Event tags can overlap.

## 2. Connect an authorized EMR session

This step sends real AWS requests and can incur costs. Use only with the resource owner's approval. For a local API restart with a ready session and intact cache, go to step 3.

- Use an authenticated AWS CLI profile with access to the project’s S3 data, jobs and bridge prefixes and permission to inspect EMR and submit steps. The cluster needs access to the service code, model and bridge.
- The [replay loader](../scripts/game_monitor/prepare_game_monitor.py) sets `SOURCE` and `GAME_ID` for game `0022201224`. The [launcher](../scripts/game_monitor/run_emr_monitor.py) sets `MODEL`, `JOBS_ROOT` and `BRIDGE_ROOT`. Changing the AWS profile does not redirect these private paths. For a separate environment, consult the [course reproduction branch](https://github.com/BarryNiu-Wahaha/beat-the-spread/blob/submission/course-zip-instructions/README.md) and [data inventory](../data/README.md) before provisioning anything.
- Use an existing Spark cluster in `us-east-1`. The launcher checks for `WAITING` or `RUNNING`, rejects `AutoTerminate=true` and requires at least 600 seconds if an idle timeout is configured with the default launcher settings.

Replace both placeholders and verify the account.

```powershell
$AwsProfile = 'YOUR_PROFILE'
$ClusterId = 'j-YOUR-CLUSTER-ID'
aws sts get-caller-identity --profile $AwsProfile --region us-east-1
```

Choose **one** command. Both request 500 baseline and 500 scenario paths.

**New service on a prepared cluster** — This rebuilds the local 223-possession replay from S3, uploads versioned service code as needed and submits a long-running EMR Step.

```powershell
python scripts/game_monitor/run_emr_monitor.py --cluster-id $ClusterId --aws-profile $AwsProfile
```

**Recheck a running service** — Requires the matching local session receipt, source version and replay. It reuses the active Step.

```powershell
python scripts/game_monitor/run_emr_monitor.py --cluster-id $ClusterId --aws-profile $AwsProfile --check-existing
```

Wait for a ready receipt. Under `.local/emr-monitor-replay/`, the API reads `manifest.json`, `game.json` and `replay.json`. The launcher records the Step in `session.json` and writes the verified S3 session address to `bridge.txt`. If startup times out, inspect the Step and receipt before retrying.

## 3. Start the local API and replay

Use the same PowerShell session or set `$AwsProfile` again. Check for an old `GAME_MONITOR_SERVICE_URL` environment variable first. It takes precedence over `bridge.txt`, and an explicit `--bridge` overrides both.

```powershell
python scripts/game_monitor/web_api.py --port 8600 --aws-profile $AwsProfile
```

Open [Trader Console](http://127.0.0.1:8600). Loading the game can trigger a forecast. At possession 1, set Dallas to **1.25×** for three-point attempts and click **Run comparison**. Look for two distributions, achieved rates and both path counts. The [timing trial scenario](../scripts/game_monitor/demo_game_scenario.json) uses **1.2×** independently.

**EMR bridge set** means the API has an address. A completed response confirms a working forecast. Restart the API after changing sessions. Ctrl+C stops the local server only. The launcher neither creates nor terminates clusters, so coordinate shutdown separately with the owner.

Intelligence Hub has separate [corpus and vector index requirements](handoffs/2026-12-01-local-vector-index.md). Keyword search uses the local corpus, semantic search uses the Qdrant index, full documents require Atlas and generated answers require `OPENAI_API_KEY`. The Dallas replay does not require these services.
