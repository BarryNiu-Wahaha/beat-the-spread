"""Start and smoke-test the current source on an existing EMR cluster.

Run from the repository root with --cluster-id and --aws-profile. This command
does not create or terminate a cluster. It uploads this checkout's service code
to a versioned S3 prefix, submits one Step, and checks a real 500+500 forecast.
"""

import argparse
from datetime import datetime, timezone
from hashlib import sha256
import json
import os
from pathlib import Path
import subprocess
import sys
import time
from urllib.parse import urlparse
from uuid import uuid4


PROJECT_ROOT = Path(__file__).resolve().parents[2]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from scripts.game_monitor.emr_monitor_client import get_forecast, post_forecast
from scripts.game_monitor.prepare_game_monitor import (
    GAME_ID, SOURCE, load_replay_snapshot, prepare_replay_snapshot,
)
from scripts.simulation.game_simulation import replay_states


MODEL = "s3://draftkings-datalake/nba-sim/simulation/models/0022201224/emr_conditional_v1-20261203"
JOBS_ROOT = "s3://draftkings-datalake/nba-sim/jobs"
BRIDGE_ROOT = "s3://draftkings-datalake/nba-sim/simulation/monitor/0022201224"
MODEL_VERSION = "emr_conditional_v1"
SERVICE_FILES = (
    PROJECT_ROOT / "scripts/game_monitor/emr_monitor_service.py",
    PROJECT_ROOT / "scripts/simulation/emr_simulation_engine.py",
)


def s3_location(uri):
    parsed = urlparse(uri)
    if parsed.scheme != "s3" or not parsed.netloc or not parsed.path.strip("/"):
        raise ValueError(f"Expected an S3 URI: {uri}")
    return parsed.netloc, parsed.path.strip("/")


def validate_cluster(cluster):
    status = cluster["Status"]
    if status["State"] not in ("WAITING", "RUNNING"):
        reason = status.get("StateChangeReason", {})
        raise RuntimeError(f"Cluster is {status['State']}: "
                           f"{reason.get('Code', '')} {reason.get('Message', '')}".strip())
    if cluster.get("AutoTerminate"):
        raise RuntimeError("Cluster has AutoTerminate enabled; inspect its idle policy first")
    if "Spark" not in {app["Name"] for app in cluster.get("Applications", [])}:
        raise RuntimeError("Cluster does not have Spark installed")


def validate_auto_termination_policy(response, minimum_seconds):
    idle_timeout = response.get("AutoTerminationPolicy", {}).get("IdleTimeout")
    if idle_timeout is not None and idle_timeout < minimum_seconds:
        raise RuntimeError(f"Cluster idle auto-termination is {idle_timeout}s; "
                           f"the smoke check needs at least {minimum_seconds}s")
    return idle_timeout


def active_monitor_step(emr, cluster_id):
    active = []
    marker = None
    while True:
        query = dict(ClusterId=cluster_id,
                     StepStates=["PENDING", "RUNNING", "CANCEL_PENDING"])
        if marker:
            query["Marker"] = marker
        page = emr.list_steps(**query)
        active.extend(step for step in page["Steps"]
                      if step["Name"].startswith("GameMonitor500"))
        marker = page.get("Marker")
        if not marker:
            break
    if len(active) > 1:
        raise RuntimeError("Multiple monitor Steps are active: "
                           + ", ".join(step["Id"] for step in active))
    return active[0] if active else None


def build_step(jobs, model, bridge, paths):
    return {
        "Name": "GameMonitor500",
        "ActionOnFailure": "CONTINUE",
        "HadoopJarStep": {
            "Jar": "command-runner.jar",
            "Args": ["spark-submit", "--py-files",
                     jobs + "/emr_simulation_engine.py",
                     jobs + "/emr_monitor_service.py", "--model", model,
                     "--paths-per-side", str(paths), "--partitions", "4",
                     "--s3-bridge", bridge],
        },
    }


def source_prefix():
    digest = sha256()
    for path in SERVICE_FILES:
        digest.update(path.name.encode("utf-8"))
        digest.update(path.read_bytes())
    return JOBS_ROOT + "/emr-online-monitor-source-" + digest.hexdigest()[:16]


def require_model(s3):
    for suffix in ("manifest/_SUCCESS", "outcome_pool/_SUCCESS"):
        bucket, key = s3_location(MODEL + "/" + suffix)
        s3.head_object(Bucket=bucket, Key=key)


def upload_sources(s3, jobs):
    from botocore.exceptions import ClientError

    for path in SERVICE_FILES:
        body = path.read_bytes()
        digest = sha256(body).hexdigest()
        bucket, key = s3_location(jobs + "/" + path.name)
        try:
            existing = s3.head_object(Bucket=bucket, Key=key)
        except ClientError as error:
            if error.response.get("Error", {}).get("Code") not in ("404", "NoSuchKey", "NotFound"):
                raise
        else:
            if existing.get("Metadata", {}).get("sha256") != digest:
                raise RuntimeError(f"Existing S3 source does not match {path.name}: {jobs}")
            continue
        s3.put_object(Bucket=bucket, Key=key, Body=body, ContentType="text/x-python",
                      Metadata={"sha256": digest})


def wait_for_result(receive, request_id, paths, step_state, timeout=180,
                    sleep=time.sleep):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        state = step_state()
        if state not in ("PENDING", "RUNNING"):
            raise RuntimeError(f"Monitor Step stopped before forecast: {state}")
        reply = receive()
        if reply.get("request_id") == request_id:
            if reply.get("status") == "failed":
                raise RuntimeError(f"EMR forecast failed: {reply.get('error')}")
            if reply.get("status") == "ready":
                result = reply.get("result") or {}
                baseline = (result.get("baseline") or {}).get("runs")
                scenario = (result.get("scenario") or {}).get("runs")
                if (baseline, scenario) != (paths, paths):
                    raise RuntimeError(f"Expected {paths}+{paths} paths; got "
                                       f"{baseline}+{scenario}")
                return reply
        sleep(2)
    raise TimeoutError(f"No matching {paths}+{paths} forecast within {timeout}s")


def validate_saved_session(receipt, cluster_id, step_id, args, jobs):
    if receipt.get("cluster_id") != cluster_id or receipt.get("step_id") != step_id:
        raise RuntimeError("Saved session belongs to a different Step")
    if receipt.get("jobs") != jobs:
        raise RuntimeError("Local service source differs from the running Step")
    expected = build_step(jobs, receipt["model"], receipt["bridge"], 500)
    if args != expected["HadoopJarStep"]["Args"]:
        raise RuntimeError("Running Step parameters differ from the saved session")


def record_check(receipt, reply, round_trip, kind):
    check = dict(check_kind=kind,
                 baseline_paths=reply["result"]["baseline"]["runs"],
                 scenario_paths=reply["result"]["scenario"]["runs"],
                 simulation_seconds=reply.get("elapsed_seconds"),
                 request_round_trip_seconds=round_trip)
    receipt.setdefault("checks", []).append(check)
    receipt.update(status="ready", **check)
    return receipt


def save_json(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, indent=2) + "\n", encoding="utf-8")


def git_value(*args):
    result = subprocess.run(["git", *args], cwd=PROJECT_ROOT,
                            capture_output=True, text=True, check=True)
    return result.stdout.strip()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cluster-id", required=True)
    parser.add_argument("--aws-profile", required=True)
    parser.add_argument("--region", default="us-east-1")
    parser.add_argument("--cache", type=Path, default=Path(".local/emr-monitor-replay"))
    parser.add_argument("--timeout", type=int, default=180)
    parser.add_argument("--check-existing", action="store_true",
                        help="Smoke-test the saved running Step without submitting another")
    parser.add_argument("--launch-dashboard", action="store_true")
    parser.add_argument("--port", type=int, default=8504)
    args = parser.parse_args()
    os.environ["AWS_PROFILE"] = args.aws_profile

    import boto3
    from scripts.game_monitor.game_dashboard import build_forecast_request

    session = boto3.Session(profile_name=args.aws_profile, region_name=args.region)
    emr, s3 = session.client("emr"), session.client("s3")
    cluster = emr.describe_cluster(ClusterId=args.cluster_id)["Cluster"]
    validate_cluster(cluster)
    policy = emr.get_auto_termination_policy(ClusterId=args.cluster_id)
    idle_timeout = validate_auto_termination_policy(
        policy, minimum_seconds=max(600, args.timeout + 300))
    print(f"Idle auto-termination policy: {idle_timeout or 'none'} seconds.", flush=True)
    active = active_monitor_step(emr, args.cluster_id)
    jobs = source_prefix()
    if args.check_existing:
        if not active:
            raise RuntimeError("No active monitor Step to recheck")
        receipt = json.loads((args.cache / "session.json").read_text(encoding="utf-8"))
        receipt["idle_timeout_seconds"] = idle_timeout
        step_id = active["Id"]
        detail = emr.describe_step(ClusterId=args.cluster_id, StepId=step_id)["Step"]
        validate_saved_session(receipt, args.cluster_id, step_id,
                               detail["Config"]["Args"], jobs)
        bridge = receipt["bridge"]
        game, replay = load_replay_snapshot(args.cache)
        print(f"Rechecking running Step {step_id}; no Step will be submitted.", flush=True)
    else:
        if active:
            raise RuntimeError(f"Monitor Step {active['Id']} is already {active['Status']['State']}; "
                               "use --check-existing to verify it without submitting another")
        require_model(s3)
        print("Cluster and saved model are ready; preparing the single-game replay.", flush=True)
        manifest = prepare_replay_snapshot(SOURCE, args.cache, GAME_ID)
        if manifest["audit_status"] != "accepted" or manifest["replay_possessions"] != 223:
            raise RuntimeError("Replay verification did not match the accepted 223 possessions")
        game, replay = load_replay_snapshot(args.cache)
        upload_sources(s3, jobs)
        run_id = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S") + "-" + uuid4().hex[:8]
        bridge = BRIDGE_ROOT + "/session-" + run_id
        step = build_step(jobs, MODEL, bridge, 500)
        step_id = emr.add_job_flow_steps(JobFlowId=args.cluster_id, Steps=[step])["StepIds"][0]
        receipt = dict(cluster_id=args.cluster_id, step_id=step_id, bridge=bridge,
                       jobs=jobs, model=MODEL, branch=git_value("branch", "--show-current"),
                       commit=git_value("rev-parse", "HEAD"), replay_possessions=223,
                       idle_timeout_seconds=idle_timeout, status="submitted")
        save_json(args.cache / "session.json", receipt)
        print(f"Submitted {step_id}; waiting for a real 500+500 forecast.", flush=True)

    state = replay_states(game, replay)[0]
    weights = {"3pt": 1.25, "2pt": 1.0, "turnover": 1.0, "pace": 1.0, "ft": 1.0}
    scenario = dict(team=int(game["home_team_id"]), horizon="Rest of game",
                    weights=weights, spread=-6.5, activation_index=0)
    request = build_forecast_request(game, state, scenario, MODEL_VERSION, replay)
    request_id = uuid4().hex
    started = time.monotonic()
    post_forecast(bridge, "", {**request, "request_id": request_id})

    def step_state():
        detail = emr.describe_step(ClusterId=args.cluster_id, StepId=step_id)["Step"]
        state_name = detail["Status"]["State"]
        if state_name in ("PENDING", "RUNNING"):
            cluster_state = emr.describe_cluster(ClusterId=args.cluster_id)["Cluster"]["Status"]
            if cluster_state["State"] in ("TERMINATED", "TERMINATED_WITH_ERRORS", "TERMINATING"):
                reason = cluster_state.get("StateChangeReason", {})
                raise RuntimeError(f"Cluster {cluster_state['State']}: "
                                   f"{reason.get('Code', '')} {reason.get('Message', '')}")
        return state_name

    reply = wait_for_result(lambda: get_forecast(bridge, ""), request_id, 500,
                            step_state, timeout=args.timeout)
    round_trip = time.monotonic() - started
    record_check(receipt, reply, round_trip,
                 "recheck" if args.check_existing else "initial")
    save_json(args.cache / "session.json", receipt)
    (args.cache / "bridge.txt").write_text(bridge + "\n", encoding="utf-8")
    print(json.dumps(receipt, indent=2), flush=True)
    if args.launch_dashboard:
        environment = {**os.environ, "GAME_MONITOR_SERVICE_URL": bridge}
        environment.pop("GAME_MONITOR_PREVIEW", None)
        subprocess.run([sys.executable, "-m", "streamlit", "run",
                        str(PROJECT_ROOT / "scripts/game_monitor/game_dashboard.py"),
                        "--server.port", str(args.port)], cwd=PROJECT_ROOT,
                       env=environment, check=True)


if __name__ == "__main__":
    main()
