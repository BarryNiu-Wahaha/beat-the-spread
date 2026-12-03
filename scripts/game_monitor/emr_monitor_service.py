"""Long-lived private EMR driver service for possession-triggered forecasts.

Start after building the versioned outcome pool. The service keeps the compact
model on the Spark driver and broadcasts it once to executors. Each request
runs fresh baseline and scenario paths; only the newest request is publishable.
"""

import argparse
from concurrent.futures import ThreadPoolExecutor
import json
import os
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
import sys
from threading import Lock
import time
from urllib.parse import urlparse

PROJECT_ROOT = Path(__file__).resolve().parents[2]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

try:
    from scripts.simulation.emr_simulation_engine import run_distributed
except ModuleNotFoundError:
    from emr_simulation_engine import run_distributed


class MonitorCoordinator:
    """Own the current state and discard forecasts for superseded states."""

    def __init__(self, runner, cancel_running=None):
        self.runner = runner
        self.cancel_running = cancel_running
        self.executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="forecast")
        self.lock = Lock()
        self.revision = 0
        self.future = None
        self.current = dict(status="idle", revision=0)
        self.requests = {}

    def submit(self, request):
        if not isinstance(request.get("state_index"), int) or request["state_index"] < 0:
            raise ValueError("state_index must be a nonnegative integer")
        request_id = request.get("request_id")
        if not isinstance(request_id, str) or not request_id:
            raise ValueError("request_id is required")
        with self.lock:
            if request_id in self.requests:
                return dict(self.requests[request_id])
            old_revision = self.revision
            if self.future is not None:
                self.future.cancel()
            self.revision += 1
            revision = self.revision
            payload = {**request, "revision": revision}
            acknowledgment = dict(status="pending", revision=revision,
                                  state_index=request["state_index"],
                                  request_id=request_id)
            self.current = {**acknowledgment, "submitted_at": time.time()}
            self.requests[request_id] = acknowledgment
            self.future = self.executor.submit(self._execute, payload)
        if old_revision and self.cancel_running:
            self.cancel_running(old_revision)
        return dict(acknowledgment)

    def _execute(self, request):
        started = time.monotonic()
        try:
            result = self.runner(request)
            status, error = "ready", None
        except Exception as exc:
            result, status, error = None, "failed", str(exc)
        with self.lock:
            if request["revision"] == self.revision:
                self.current = dict(status=status, revision=self.revision,
                                    state_index=request["state_index"],
                                    request_id=request["request_id"],
                                    elapsed_seconds=time.monotonic() - started,
                                    result=result, error=error)

    def snapshot(self):
        with self.lock:
            return dict(self.current)

    def close(self):
        self.executor.shutdown(wait=True, cancel_futures=True)


def make_handler(coordinator, token, game_id, model_version):
    """Bind one game's model and bearer token to a small JSON HTTP protocol."""
    class Handler(BaseHTTPRequestHandler):
        def _send(self, code, value):
            body = json.dumps(value).encode("utf-8")
            self.send_response(code)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def _authorized(self):
            if self.headers.get("Authorization") != f"Bearer {token}":
                self._send(401, {"error": "Unauthorized"})
                return False
            return True

        def do_GET(self):
            if not self._authorized():
                return
            if self.path != "/forecast":
                self._send(404, {"error": "Unknown route"})
                return
            self._send(200, {**coordinator.snapshot(), "game_id": game_id,
                             "model_version": model_version})

        def do_POST(self):
            if not self._authorized():
                return
            if self.path != "/forecast":
                self._send(404, {"error": "Unknown route"})
                return
            try:
                length = int(self.headers.get("Content-Length", "0"))
                if length < 1 or length > 65536:
                    raise ValueError("Invalid request length")
                request = json.loads(self.rfile.read(length))
                if request.get("game_id") != game_id:
                    raise ValueError("Request game does not match model")
                if request.get("model_version") != model_version:
                    raise ValueError("Request model version does not match loaded model")
                if not isinstance(request.get("state"), dict):
                    raise ValueError("Missing confirmed possession state")
                response = coordinator.submit(request)
            except (ValueError, TypeError, json.JSONDecodeError) as error:
                self._send(400, {"error": str(error)})
                return
            self._send(202, response)

    return Handler


def serve_s3_bridge(coordinator, location, game_id, model_version):
    """Exchange current requests and results through IAM-protected S3 objects."""
    import boto3
    from botocore.exceptions import ClientError

    parsed = urlparse(location)
    if parsed.scheme != "s3" or not parsed.netloc or not parsed.path.strip("/"):
        raise ValueError("--s3-bridge needs an S3 bucket and prefix")
    bucket, prefix = parsed.netloc, parsed.path.strip("/").rstrip("/")
    request_key = prefix + "/requests/latest.json"
    response_key = prefix + "/responses/latest.json"
    client = boto3.client("s3")

    def latest_request():
        try:
            response = client.get_object(Bucket=bucket, Key=request_key)
        except ClientError as error:
            if error.response.get("Error", {}).get("Code") in ("NoSuchKey", "404"):
                return None
            raise
        return json.load(response["Body"])

    submitted = published = None
    while True:
        request = latest_request()
        if request and request.get("request_id") != submitted:
            if request.get("game_id") != game_id or request.get("model_version") != model_version:
                raise ValueError("S3 request game or model version does not match service")
            coordinator.submit(request)
            submitted = request["request_id"]
        snapshot = coordinator.snapshot()
        current_id = snapshot.get("request_id")
        if (snapshot["status"] in ("ready", "failed") and current_id != published
                and request and request.get("request_id") == current_id):
            body = {**snapshot, "revision": current_id, "game_id": game_id,
                    "model_version": model_version}
            client.put_object(Bucket=bucket, Key=response_key,
                              Body=json.dumps(body).encode("utf-8"),
                              ContentType="application/json")
            published = current_id
        time.sleep(0.5)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model", required=True, help="Versioned output prefix from model builder")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("--paths-per-side", type=int, default=10000)
    parser.add_argument("--partitions", type=int, default=32)
    parser.add_argument("--s3-bridge", help="S3 request/response prefix for a private cluster")
    args = parser.parse_args()
    token = os.environ.get("GAME_MONITOR_API_TOKEN")
    if not token and not args.s3_bridge:
        raise ValueError("Set GAME_MONITOR_API_TOKEN in the service environment")
    from pyspark.sql import SparkSession
    spark = SparkSession.builder.appName("NBA possession-triggered monitor").getOrCreate()
    manifest = json.loads(spark.read.text(args.model.rstrip("/") + "/manifest").first().value)
    from pyspark.sql import functions as F
    game = (spark.read.parquet(manifest["source"].rstrip("/") + "/dim_game")
            .where(F.col("game_id") == manifest["game_id"])
            .select(F.col("home_team_id").cast("long").alias("home_team_id"),
                    F.col("away_team_id").cast("long").alias("away_team_id")).first())
    if game is None:
        raise ValueError("Model game is missing from the source warehouse")
    game_teams = (int(game.home_team_id), int(game.away_team_id))
    pool = spark.read.parquet(args.model.rstrip("/") + "/outcome_pool")
    pool = pool.where((F.col("group_type") != "team")
                      | F.col("team_id").isin(*game_teams))
    pool_rows = [row.asDict() for row in pool.collect()]
    if not pool_rows:
        raise ValueError("Outcome pool is empty")
    broadcast = spark.sparkContext.broadcast(pool_rows)

    def run(request):
        spark.sparkContext.setJobGroup(f"monitor-{request['revision']}",
                                      f"Game {manifest['game_id']} state {request['state_index']}",
                                      interruptOnCancel=True)
        result = run_distributed(
            spark, (), request["state"], request.get("weights"),
            int(request["team_id"]), int(request.get("seed", 100000 + request["state_index"])),
            args.paths_per_side, float(request.get("spread", -6.5)), args.partitions,
            request.get("active_possessions"), broadcasted_rows=broadcast)
        return dict(**result, paths_per_side=args.paths_per_side,
                    seed=request.get("seed", 100000 + request["state_index"]))

    coordinator = MonitorCoordinator(
        run, cancel_running=lambda revision: spark.sparkContext.cancelJobGroup(
            f"monitor-{revision}"))
    try:
        if args.s3_bridge:
            print(json.dumps(dict(s3_bridge=args.s3_bridge,
                                  game_id=manifest["game_id"],
                                  model_version=manifest["model_version"],
                                  paths_per_side=args.paths_per_side)), flush=True)
            serve_s3_bridge(coordinator, args.s3_bridge,
                            manifest["game_id"], manifest["model_version"])
        else:
            server = ThreadingHTTPServer((args.host, args.port), make_handler(
                coordinator, token, manifest["game_id"], manifest["model_version"]))
            try:
                server.serve_forever()
            finally:
                server.server_close()
    finally:
        coordinator.close()
        broadcast.unpersist()
        spark.stop()


if __name__ == "__main__":
    main()
