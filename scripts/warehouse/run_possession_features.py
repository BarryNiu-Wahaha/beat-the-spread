"""Plan a single finite Spark rebuild. Upload or submit only with --submit."""
import argparse
from datetime import datetime, timezone
from hashlib import sha256
import json
from pathlib import Path
import re
import sqlite3
from uuid import uuid4

import pyarrow as pa
import pyarrow.parquet as pq

from scripts.warehouse.possession_features import BOX, team_rows

BUCKET = "draftkings-datalake"
PREFIX = "nba-sim/warehouse/possession-features"
FILES = ("emr_possession_features.py", "possession_features.py")


def export_boxes(database, path):
    """Export only team totals needed to compute prior-game rates, no player data."""
    columns = ["season_id", "game_id", "game_date", "min", "team_id_home", "team_id_away"]
    columns += [f"{field}_{side}" for side in ("home", "away") for field in BOX]
    sql = f"SELECT {','.join(columns)} FROM game WHERE season_type='Regular Season' AND " \
          "game_date >= '2013-10-01' AND game_date < '2023-03-01' ORDER BY game_date,game_id"
    with sqlite3.connect(database.resolve().as_uri() + "?mode=ro", uri=True) as db:
        db.execute("PRAGMA query_only=ON")
        rows = [dict(zip(columns, row)) for row in db.execute(sql)]
    if not rows or len({r["game_id"] for r in rows}) != len(rows):
        raise ValueError("No source games or duplicate game ID")
    for row in rows:
        row["game_date"] = row["game_date"][:10]
        for name in columns:
            if name not in ("game_date", "game_id"):
                row[name] = int(row[name])
        list(team_rows(row))
    pq.write_table(pa.Table.from_pylist(rows), path, compression="snappy")
    return len(rows)


def make_plan(directory, database):
    if not re.fullmatch("[A-Za-z0-9_-]{1,70}", directory.name):
        raise ValueError("Use a unique run name")
    directory.mkdir(parents=True, exist_ok=False)
    count = export_boxes(database, directory / "team_totals.parquet")
    for name in FILES:
        (directory / name).write_bytes(Path(__file__).with_name(name).read_bytes())
    root = f"s3://{BUCKET}/{PREFIX}/{directory.name}"
    hashes = {name: sha256((directory / name).read_bytes()).hexdigest()
              for name in (*FILES, "team_totals.parquet")}
    step = dict(Name="PossessionFeatures-" + directory.name, ActionOnFailure="CONTINUE",
                HadoopJarStep=dict(Jar="command-runner.jar", Args=[
                    "spark-submit", "--master", "yarn", "--deploy-mode", "client",
                    "--conf", "spark.sql.shuffle.partitions=32", "--py-files",
                    root + "/inputs/possession_features.py", root + "/inputs/emr_possession_features.py",
                    "--root", root]))
    return dict(root=root, box_games=count, hashes=hashes, step=step)


def clients(profile):
    import boto3
    session = boto3.Session(profile_name=profile, region_name="us-east-1")
    return session.client("s3"), session.client("emr")


def submit(plan, directory, profile, cluster):
    s3, emr = clients(profile)
    info = emr.describe_cluster(ClusterId=cluster)["Cluster"]
    if info["Status"]["State"] not in ("RUNNING", "WAITING"):
        raise ValueError("Cluster is not ready")
    if "Spark" not in [app["Name"] for app in info["Applications"]]:
        raise ValueError("Spark is required")
    if emr.list_steps(ClusterId=cluster, StepStates=["PENDING", "RUNNING", "CANCEL_PENDING"])["Steps"]:
        raise ValueError("Cluster queue is busy")
    prefix = f"{PREFIX}/{directory.name}/"
    if s3.list_objects_v2(Bucket=BUCKET, Prefix=prefix, MaxKeys=1).get("KeyCount"):
        raise ValueError("Output already exists")
    for name, digest in plan["hashes"].items():
        body = (directory / name).read_bytes()
        if sha256(body).hexdigest() != digest:
            raise ValueError("Input changed before submission")
        s3.put_object(Bucket=BUCKET, Key=prefix + "inputs/" + name, Body=body,
                      ServerSideEncryption="AES256", IfNoneMatch="*")
    response = emr.add_job_flow_steps(JobFlowId=cluster, Steps=[plan["step"]])
    plan.update(cluster=cluster, step_id=response["StepIds"][0],
                submitted=datetime.now(timezone.utc).isoformat())
    (directory / "receipt.json").write_text(json.dumps(plan, indent=2), encoding="utf-8")


def fetch(directory, profile):
    receipt = json.loads((directory / "receipt.json").read_text(encoding="utf-8"))
    s3, emr = clients(profile)
    step = emr.describe_step(ClusterId=receipt["cluster"], StepId=receipt["step_id"])["Step"]
    if step["Status"]["State"] != "COMPLETED":
        raise ValueError(step["Status"])
    for table in ("team_form", "possession_context", "verified"):
        prefix = f"{PREFIX}/{directory.name}/{table}/"
        pages = s3.get_paginator("list_objects_v2").paginate(Bucket=BUCKET, Prefix=prefix)
        for page in pages:
            for obj in page.get("Contents", []):
                key = obj["Key"]
                name = key[len(prefix):]
                if not re.fullmatch(r"(season_id=\d+/)?(part-[\w.-]+|_SUCCESS)", name):
                    continue
                path = directory / table / name
                path.parent.mkdir(parents=True, exist_ok=True)
                s3.download_file(BUCKET, key, str(path))
                if path.stat().st_size != obj["Size"]:
                    raise ValueError("Truncated download")
        if not (directory / table / "_SUCCESS").exists():
            raise ValueError("Missing completion marker for " + table)
    print(next((directory / "verified").glob("part-*")).read_text(encoding="utf-8"))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--database", type=Path, default=Path("data/raw/nba.sqlite"))
    parser.add_argument("--directory", type=Path)
    parser.add_argument("--cluster-id")
    parser.add_argument("--profile")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--submit", action="store_true")
    mode.add_argument("--fetch", action="store_true")
    args = parser.parse_args()
    if args.fetch:
        if not args.directory:
            parser.error("--fetch needs the original --directory")
        return fetch(args.directory, args.profile)
    directory = args.directory or Path(".local/feature-study") / (
        datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ-") + uuid4().hex[:8])
    if args.submit and not args.cluster_id:
        parser.error("--submit needs --cluster-id")
    plan = make_plan(directory, args.database)
    (directory / "plan.json").write_text(json.dumps(plan, indent=2), encoding="utf-8")
    if args.submit:
        submit(plan, directory, args.profile, args.cluster_id)
    print(json.dumps(plan, indent=2))


if __name__ == "__main__":
    main()
