# Restart the 500-path EMR game monitor

> **Current two-view React app:** Use the short [manual PowerShell rerun instructions](2026-12-03-game-desk-react-ui.md#manual-rerun-in-powershell). Open <http://127.0.0.1:8600>. The longer steps below document the older Streamlit workflow and EMR recovery details.

> Current branch automation and the 2026-12-03 retest are recorded in [the automation handoff](2026-12-03-emr-monitor-automation-and-retest.md). Use `scripts/game_monitor/run_emr_monitor.py --cluster-id NEW_ID --aws-profile PROFILE` after manually creating a cluster if you want the source upload, Step submission, Bridge matching, and 500+500 smoke check in one command. The manual procedure below remains available for inspection and recovery.

Local source files are now split by responsibility: `scripts/warehouse/` creates the S3 warehouse, `scripts/simulation/` holds the model builder and path engines, and `scripts/game_monitor/` holds replay preparation, the service, dashboard, and pace trial. The saved S3 job objects below retain their original basenames and are unchanged by this local layout update. See the [script layout handoff](2026-12-03-script-responsibility-layout.md).

This runbook reproduces the working **single-game dashboard** after the current EMR cluster is terminated. Run the PowerShell commands from the repository root (`D:\Downloads\BIG_DATA\Project` on the tested laptop). The first page combines Game Monitoring and What-if Simulator; the second is Research & Review. A confirmed replay possession triggers a fresh remaining-game forecast: **500 baseline paths**, plus **500 Trader scenario paths** when a scenario is active. Each path simulates all remaining possessions through the final score.

On the tested one-Core cluster, one idle-separated local request took 19.11 seconds and the immediately following request took 6.41 seconds end to end. These are observations, not a guaranteed latency on a replacement cluster. The full 178/222 live-pace gate was not completed.

## What survives cluster termination

| Item | Persistent location | Checked on 2026-12-03 |
| --- | --- | --- |
| Full possession warehouse | `s3://draftkings-datalake/nba-sim/warehouse/regular-season/regular-20261129-mx2nzjyg/` | Source of the existing model and replay |
| Ready-to-use conditional model | `s3://draftkings-datalake/nba-sim/simulation/models/0022201224/emr_conditional_v1-20261203/` | `manifest/_SUCCESS` and `outcome_pool/_SUCCESS` read back; manifest records 4,732,898 eligible pregame possessions, including accepted and retained partial rows, with no sample cap |
| Spark service code | `s3://draftkings-datalake/nba-sim/jobs/emr-online-monitor-20261203/` | `emr_monitor_service.py` and `emr_simulation_engine.py` exist and ran on EMR |
| Local application code | Git branch `main` | The tested feature was restored and merged into `main` on 2026-12-03; the feature branch remains available |

The old cluster `j-0216127XF1HMCQ1D7IU` was confirmed `TERMINATED` on 2026-12-03. **After termination**, both saved model `_SUCCESS` markers, all 26 outcome-pool Parquet parts (27 objects including `_SUCCESS`, 32,709,282 bytes total), the manifest JSON with the expected game/version/counts, and all job scripts were still readable in S3; `prepare_game_monitor.py --replay-only` rebuilt an accepted, 223-possession local replay from S3 without EMR. The bucket returned `NoSuchLifecycleConfiguration` when checked, so no S3 lifecycle expiration rule was configured at that point. EMR termination destroys the **running Spark service, its RAM cache, EMR/HDFS state, instance IDs and old Step IDs**. It does **not** require rebuilding the model or re-running RDS/play-by-play ETL while the S3 objects above remain. A new cluster gets a new cluster ID; create a **new S3 bridge session prefix** to avoid old request/response objects. Exact Monte Carlo histogram counts are not promised across restarts, but the same model, game, path budget, controls and two-curve behavior are reproducible.

## 1. Prepare the laptop and AWS profile

Open PowerShell in the repository root. Use the branch whose local service and dashboard code you want to test; the automation records its name and commit. The pilot originally ran from `feature/emr-online-monitor`, and its tested feature code was merged into `main` on 2026-12-03.

If you have uncommitted UI edits, save or commit them before pulling; do not discard them just to run these commands.

```powershell
git branch --show-current
git status --short

$Profile = '699092321599_msba-699092321599-student-role'
$Region = 'us-east-1'
$env:AWS_PROFILE = $Profile
aws --version
aws sts get-caller-identity --profile $Profile --region $Region
```

If the AWS identity command reports an expired SSO session, run `aws sso login --profile $Profile` and retry. Do not paste access keys into the repository or the Step command. Use the existing `msba` Python environment if available; otherwise install `requirements.txt` into a suitable Python environment. `boto3`, Streamlit, SimPy and PyArrow are required locally.

```powershell
$Python = 'D:/Miniconda3/envs/msba/python.exe'
if (-not (Test-Path -LiteralPath $Python)) { $Python = 'python' }
& $Python -c 'import boto3, streamlit, simpy, pyarrow; print("Local packages OK")'
```

Confirm that the saved model is complete. The `_SUCCESS` objects are Spark completion markers; each command should exit successfully.

```powershell
$Model = 's3://draftkings-datalake/nba-sim/simulation/models/0022201224/emr_conditional_v1-20261203'
$Jobs = 's3://draftkings-datalake/nba-sim/jobs/emr-online-monitor-20261203'
aws s3 ls "$Model/manifest/_SUCCESS" --profile $Profile --region $Region
aws s3 ls "$Model/outcome_pool/_SUCCESS" --profile $Profile --region $Region
aws s3 ls "$Jobs/emr_monitor_service.py" --profile $Profile --region $Region
aws s3 ls "$Jobs/emr_simulation_engine.py" --profile $Profile --region $Region
```

## 2. Create a replacement EMR cluster

In the AWS console, choose **us-east-1 → Amazon EMR on EC2 → Create cluster**. The tested configuration was:

| Setting | Tested value |
| --- | --- |
| Release | `emr-7.14.0` |
| Applications | Spark (the old cluster also had Hadoop, Hive and Livy) |
| Instances | 1 Primary `m4.xlarge` + 1 Core `m4.xlarge`; Step concurrency 1 |
| Keep cluster alive | Auto-terminate off (`AutoTerminate=false` on the tested cluster) |
| Subnet | `subnet-070bd5e424f7de483` (private; no public IP was assigned) |
| Service role | `EMR_DefaultRole_V2` |
| EC2 instance profile | `EMR_EC2_DefaultRole` |
| EC2 key pair | `forbigdata-1112` was selected; the S3 bridge does not need SSH |

The EMR instance role must be able to read the warehouse, model and job-script S3 prefixes and read/write the bridge prefix below. The local AWS profile must be able to read those S3 objects, write bridge requests, and submit/describe EMR Steps. The tested student role had these permissions. You may enable EMR S3 logging for easier troubleshooting; the previous cluster had no `LogUri` and this is not needed for the dashboard itself. Different node types or Core counts may change timing. Wait until the new cluster shows `WAITING`, and copy its **new** cluster ID.

## 3. Submit the long-running 500-path service Step

Continue in PowerShell with the variables from step 1. Replace the example cluster ID. The unique run ID gives this session a clean S3 request/response mailbox. Keep the printed `$Bridge` value for the local dashboard.

```powershell
$ClusterId = 'j-REPLACE-WITH-NEW-CLUSTER-ID'
$RunId = Get-Date -Format 'yyyyMMdd-HHmmss'
$Bridge = "s3://draftkings-datalake/nba-sim/simulation/monitor/0022201224/session-$RunId"
$StepSpec = "Type=Spark,Name=GameMonitor500,ActionOnFailure=CONTINUE,Args=[--py-files,$Jobs/emr_simulation_engine.py,$Jobs/emr_monitor_service.py,--model,$Model,--paths-per-side,500,--partitions,4,--s3-bridge,$Bridge]"
$StepId = aws emr add-steps --cluster-id $ClusterId --steps $StepSpec --profile $Profile --region $Region --query 'StepIds[0]' --output text
"Step: $StepId"
"Bridge: $Bridge"
New-Item -ItemType Directory -Force .local/emr-monitor-replay | Out-Null
Set-Content -Path .local/emr-monitor-replay/bridge.txt -Value $Bridge
```

The old cluster used Step `s-068979425D5ZCFHBPCJE`; **do not reuse that ID**. If `$StepId` is empty or does not start with `s-`, the submission failed and you should not start the dashboard yet. Check the new one:

```powershell
aws emr describe-step --cluster-id $ClusterId --step-id $StepId --profile $Profile --region $Region --query 'Step.Status' --output json
```

The service Step should remain `RUNNING` while the dashboard is usable; it is a deliberately long-running Spark job. A newly submitted Step can show `PENDING` while EMR starts it and may take roughly 30–60 seconds to load the saved model. `RUNNING` alone does not prove readiness; the dashboard verification in step 4 does. If it becomes `FAILED`, read `Step.Status.FailureDetails` or the EMR console Step details. Recheck S3 access, model markers, branch/script versions and instance capacity.

## 4. Rebuild the tiny replay cache and open Streamlit locally

The replay cache is a local copy of the observed **one game**, not a 100,000-row historical sample and not precomputed forecasts. The command below regenerates it from the S3 warehouse after any laptop restart. Use the **same `$Bridge`** printed in step 3; if opening a new PowerShell, reassign `$Profile`, `$Region`, `$Python`, then recover `$Bridge` with `$Bridge = Get-Content .local/emr-monitor-replay/bridge.txt`.

```powershell
& $Python scripts/game_monitor/prepare_game_monitor.py --replay-only --aws-profile $Profile --destination .local/emr-monitor-replay
$env:AWS_PROFILE = $Profile
$env:GAME_MONITOR_SERVICE_URL = $Bridge
Remove-Item Env:GAME_MONITOR_PREVIEW -ErrorAction SilentlyContinue
& $Python -m streamlit run scripts/game_monitor/game_dashboard.py --server.port 8504
```

Open `http://127.0.0.1:8504` in your browser. The terminal should stay open while Streamlit runs. If port 8504 is occupied by an earlier Streamlit process, stop that process with Ctrl+C in its terminal or choose another port in the command. The first page should be **Game Monitoring + Simulator**; the second should be **Research & Review**. There must be no `UI PREVIEW` banner. Choose a possession or Auto play, set the five weights, and click **Run comparison**. The chart label should say **500 baseline paths + 500 scenario paths** when the scenario is active. Without a scenario it should show 500 baseline paths. The first request after EMR starts can be slower than later warm requests; short real possessions may expire before results return, in which case the page discards the old forecast.

The S3 bridge uses the AWS profile's IAM access; it does not require `GAME_MONITOR_API_TOKEN`. If you change **only** `game_dashboard.py` or other local UI code later, restart Streamlit to see the change; the same saved model and running EMR service can continue. If you change `emr_monitor_service.py` or `emr_simulation_engine.py`, upload the new files to a fresh S3 jobs prefix and submit a new service Step. Do not overwrite the tested `emr-online-monitor-20261203/` scripts when keeping this pilot reproducible.

For a future upload, the local service source is `scripts/game_monitor/emr_monitor_service.py`; the engine and model builder sources are `scripts/simulation/emr_simulation_engine.py` and `scripts/simulation/build_emr_simulation_model.py`. Keep their S3 object basenames as shown in the Step commands.

For a quick technical check after a page request, use this in another PowerShell with the same variables:

```powershell
aws s3 ls "$Bridge/requests/latest.json" --profile $Profile --region $Region
aws s3 ls "$Bridge/responses/latest.json" --profile $Profile --region $Region
$Reply = aws s3 cp "$Bridge/responses/latest.json" - --no-progress --profile $Profile --region $Region | ConvertFrom-Json
$Reply.status
$Reply.result.baseline.runs
$Reply.result.scenario.runs
```

Expect `ready`, then `500` for baseline and `500` for scenario after a comparison request. If the page loads but stays on “Simulating”, confirm that the Step is still `RUNNING`, the local URL and Step use **exactly the same `$Bridge`**, and the IAM roles can access that prefix. HTTP 200 from Streamlit only means the webpage server started; it does not prove EMR returned a forecast. Do not set `GAME_MONITOR_PREVIEW=1` for the real demo.

## 5. Finish the demo; optional model recovery

Stop local Streamlit with Ctrl+C. The hidden Streamlit process used in the pilot (PID 34764) was verified and stopped after the old EMR cluster terminated, so it should not reserve port 8504. Terminating the EMR cluster also stops its service Step. If keeping the cluster but stopping only the service, use `aws emr cancel-steps --cluster-id $ClusterId --step-ids $StepId --step-cancellation-option SEND_INTERRUPT --profile $Profile --region $Region`. The S3 warehouse, model and scripts remain. No RDS connection, HDFS transfer, raw 13-million-event read or model rebuild is needed for an ordinary restart.

Only if the saved model has been deleted, submit the existing S3 builder script as a separate Spark Step **before** starting the service, using a **new** model output prefix (the builder refuses to overwrite an existing prefix):

```powershell
$NewModel = "s3://draftkings-datalake/nba-sim/simulation/models/0022201224/emr_conditional_v1-$RunId"
$BuildSpec = "Type=Spark,Name=PrepareGame0022201224Model,ActionOnFailure=CONTINUE,Args=[$Jobs/build_emr_simulation_model.py,--game-id,0022201224,--output,$NewModel]"
$BuildStepId = aws emr add-steps --cluster-id $ClusterId --steps $BuildSpec --profile $Profile --region $Region --query 'StepIds[0]' --output text
aws emr describe-step --cluster-id $ClusterId --step-id $BuildStepId --profile $Profile --region $Region --query 'Step.Status' --output json
```

Wait for `COMPLETED`, then check `$NewModel/manifest/_SUCCESS` and `$NewModel/outcome_pool/_SUCCESS`, set `$Model = $NewModel`, and submit the service Step from section 3. The previous builder's verified manifest counts are in [the pilot handoff](2026-12-03-emr-online-monitor-live-pilot.md). Do not substitute the old local 100,000-row sample preparation for this EMR model.

The earlier 1× timing trial was stopped for manual demo at **52/59** on-time starts; the full **178/222** target remains unverified. Run `measure_emr_monitor_pace.py` later only when nobody is using this same bridge, because the benchmark and the page would supersede each other's requests. Do not present the partial result as a completed acceptance test.
