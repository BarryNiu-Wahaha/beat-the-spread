"""Prepare or explicitly submit one finite trader-value EMR batch.

Default is an offline plan. Actual S3 uploads and EMR submission require both
--submit and --cluster-id. Never creates or terminates a cluster or edits a Bridge.
"""

import argparse
from datetime import datetime, timezone
from hashlib import sha256
import json
from pathlib import Path
import re
import sys
from uuid import uuid4

PROJECT_ROOT = Path(__file__).resolve().parents[2]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from scripts.simulation.trader_value import validate_config

OUTPUT_ROOT = "s3://draftkings-datalake/nba-sim/simulation/validation/trader70"
FILES = ("emr_trader_validation.py", "trader_value.py",
         "build_emr_simulation_model.py", "emr_simulation_engine.py")
DEFAULT_CONFIG = PROJECT_ROOT / "data/metadata/trader_validation_70.json"


def file_hash(name):
    return sha256((Path(__file__).parent / name).read_bytes()).hexdigest()


def submission_plan(config, run_id):
    validate_config(config)
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]{0,90}", run_id):
        raise ValueError("run-id must contain only letters, digits, underscores or hyphens")
    reuse = bool(config.get("reuse_run"))
    if reuse:
        from scripts.simulation.trader_strength import validate_sweep
        validate_sweep(config)
        if config["reuse_engine_sha256"] != file_hash("emr_simulation_engine.py"):
            raise ValueError("Engine source differs from the original forecasts")
    files = (("emr_trader_strength.py", "trader_strength.py", "trader_value.py", "emr_simulation_engine.py")
             if reuse else FILES)
    driver = "emr_trader_strength.py" if reuse else "emr_trader_validation.py"
    if config.get("retrieval") == "knn_state_v1":
        files = (*files, "knn_state_model.py")
        if not reuse:
            files = (*files, "emr_trader_strength.py", "trader_strength.py")
    sources = {name: file_hash(name) for name in files}
    config_text = json.dumps(config, sort_keys=True, indent=2)
    digest = sha256((json.dumps(sources, sort_keys=True) + config_text).encode()).hexdigest()
    output = OUTPUT_ROOT + "/" + run_id
    jobs = output + "/sources-" + digest[:16]
    step = dict(Name=("TraderStrength-" if reuse else "TraderValue70-") + run_id, ActionOnFailure="CONTINUE",
                HadoopJarStep=dict(Jar="command-runner.jar", Args=[
                    "spark-submit", "--conf", "spark.sql.shuffle.partitions=32", "--py-files",
                    ",".join(jobs + "/" + name for name in files if name != driver),
                    jobs + "/" + driver, "--config", jobs + "/config.json",
                    "--output", output]))
    variants = 2 * len(config.get("strength_multipliers", [config["up_multiplier"]])) if reuse else 3
    forecasts = len(config["games"]) * config["decisions_per_game"] * variants
    if config.get("retrieval") == "knn_state_v1":
        variants = (2 * len(config["validation_weights"]) + int(config.get("standardize",False)) if config.get("validation_weights")
                    else 3 if reuse else 4)
        forecasts = variants * len(config["games"]) * config["decisions_per_game"]
    return dict(run_id=run_id, jobs=jobs, output=output, config_sha256=sha256(config_text.encode()).hexdigest(),
                source_sha256=sources, forecasts=forecasts,
                full_paths=forecasts * config["paths_per_forecast"], step=step,
                cloud_action="none; add --submit and --cluster-id to execute")


def require_idle_steps(emr, cluster_id):
    marker = None
    while True:
        query = dict(ClusterId=cluster_id, StepStates=["PENDING", "RUNNING", "CANCEL_PENDING"])
        if marker:
            query["Marker"] = marker
        page = emr.list_steps(**query)
        if page["Steps"]:
            raise RuntimeError("Active Steps would block or compete with this batch: "
                               + ", ".join(f"{step['Id']} ({step['Name']})" for step in page["Steps"]))
        marker = page.get("Marker")
        if not marker:
            return


def submit(config, plan, cluster_id, profile, receipt):
    import boto3
    from scripts.game_monitor.run_emr_monitor import validate_cluster

    if receipt.exists():
        raise RuntimeError(f"Receipt already exists; inspect it before resubmitting: {receipt}")
    session = boto3.Session(profile_name=profile, region_name="us-east-1")
    emr, s3 = session.client("emr"), session.client("s3")
    cluster = emr.describe_cluster(ClusterId=cluster_id)["Cluster"]
    validate_cluster(cluster)
    require_idle_steps(emr, cluster_id)
    policy = emr.get_auto_termination_policy(ClusterId=cluster_id)
    timeout = policy.get("AutoTerminationPolicy", {}).get("IdleTimeout")
    if timeout is not None and timeout < 3600:
        raise RuntimeError("Batch preparation requires at least a one-hour idle policy")
    bucket = "draftkings-datalake"
    prefix = plan["output"].split("/", 3)[3] + "/"
    if s3.list_objects_v2(Bucket=bucket, Prefix=prefix, MaxKeys=1).get("KeyCount", 0):
        raise RuntimeError("Run prefix already exists; use a new run-id and preserve the old artifacts")
    sources = Path(__file__).parent
    for name in plan["source_sha256"]:
        body = (sources / name).read_bytes()
        if sha256(body).hexdigest() != plan["source_sha256"][name]:
            raise RuntimeError("Source changed after the submission plan was built")
        s3.put_object(Bucket=bucket, Key=plan["jobs"].split("/", 3)[3] + "/" + name,
                      Body=body, ContentType="text/x-python", IfNoneMatch="*")
    body = json.dumps(config, sort_keys=True, indent=2).encode()
    s3.put_object(Bucket=bucket, Key=plan["jobs"].split("/", 3)[3] + "/config.json",
                  Body=body, ContentType="application/json", IfNoneMatch="*")
    # Check again immediately before submitting; never cancel somebody else's Step.
    require_idle_steps(emr, cluster_id)
    step_id = emr.add_job_flow_steps(JobFlowId=cluster_id, Steps=[plan["step"]])["StepIds"][0]
    result = dict(plan, cluster_id=cluster_id, step_id=step_id, idle_timeout=timeout,
                  submitted_at=datetime.now(timezone.utc).isoformat(), cloud_action="submitted")
    receipt.parent.mkdir(parents=True, exist_ok=True)
    receipt.write_text(json.dumps(result, indent=2), encoding="utf-8")
    return result


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path, default=DEFAULT_CONFIG)
    parser.add_argument("--run-id", default=None)
    parser.add_argument("--cluster-id")
    parser.add_argument("--aws-profile", default="699092321599_msba-699092321599-student-role")
    parser.add_argument("--submit", action="store_true")
    parser.add_argument("--receipt", type=Path)
    args = parser.parse_args(argv)
    if args.submit and not args.cluster_id:
        parser.error("--submit requires --cluster-id")
    config = json.loads(args.config.read_text(encoding="utf-8"))
    run_id = args.run_id or datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ-") + uuid4().hex[:8]
    plan = submission_plan(config, run_id)
    if args.submit:
        receipt = args.receipt or PROJECT_ROOT / ".local/trader-validation-70" / run_id / "submission.json"
        plan = submit(config, plan, args.cluster_id, args.aws_profile, receipt)
    print(json.dumps(plan, indent=2))
    return plan


if __name__ == "__main__":
    main()
