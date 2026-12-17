"""Local Python API and static server for the React Trader Console.

Build web/game-desk first, then run this script from the repository root. It
binds to localhost so browser code never receives AWS or OpenAI credentials.
"""

import argparse
from functools import lru_cache
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
import json
import math
import os
from pathlib import Path
import sys
from threading import Lock
import time
from urllib.parse import parse_qs, urlsplit
from uuid import uuid4


PROJECT_ROOT = Path(__file__).resolve().parents[2]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from scripts.game_monitor.emr_monitor_client import get_forecast, post_forecast
from scripts.game_monitor.forecast_request import EMR_MODEL_VERSION, build_forecast_request
from scripts.game_monitor.prepare_game_monitor import load_replay_snapshot
from scripts.simulation.game_simulation import replay_states


WEIGHTS = ("3pt", "2pt", "turnover", "pace", "ft")
HORIZONS = ("Rest of game", "Next 5 team possessions", "Next 10 team possessions")
SOURCE_TYPES = ("All sources", "news", "injury_report", "injury_source_summary")


def validated_scenario(value, game, state_index):
    """Accept only Trader settings supported by the existing EMR engine."""
    if value is None:
        return None
    if not isinstance(value, dict):
        raise ValueError("Scenario must be an object")
    try:
        team = int(value["team"])
        horizon = value["horizon"]
        spread = float(value["spread"])
        activation = int(value.get("activation_index", state_index))
        supplied = value["weights"]
    except (KeyError, TypeError, ValueError) as error:
        raise ValueError("Scenario is missing a valid team, horizon, spread or weights") from error
    if team not in (int(game["home_team_id"]), int(game["away_team_id"])):
        raise ValueError("Affected offense must be one of the replay teams")
    if horizon not in HORIZONS or activation < 0 or activation > state_index:
        raise ValueError("Scenario horizon or activation start is invalid")
    if not math.isfinite(spread) or abs(spread) > 100:
        raise ValueError("Hypothetical spread must be between -100 and 100")
    if not isinstance(supplied, dict) or set(supplied) - set(WEIGHTS):
        raise ValueError("Scenario contains an unsupported Trader weight")
    weights = {}
    for name in WEIGHTS:
        try:
            weight = float(supplied.get(name, 1.0))
        except (TypeError, ValueError) as error:
            raise ValueError(f"{name} weight must be a number") from error
        if not math.isfinite(weight) or weight < (0.25 if name == "pace" else 0) or weight > 3:
            raise ValueError(f"{name} weight is outside its allowed range")
        weights[name] = weight
    return dict(team=team, horizon=horizon, weights=weights, spread=spread,
                activation_index=activation)


@lru_cache(maxsize=1)
def research_rows():
    from scripts.RAG.research_vector_index import CORPUS
    return [json.loads(line) for line in CORPUS.read_text(encoding="utf-8").splitlines()]


def public_hit(row):
    return {key: row.get(key) for key in ("id", "doc_id", "revision", "title", "text",
                                         "source", "url", "published_at_utc", "document_type")}


class GameDeskAPI:
    def __init__(self, cache, bridge, token="", send=post_forecast, receive=get_forecast, *,
                 model_version=EMR_MODEL_VERSION, paths_per_side=500, checkpoints=None):
        self.model_version = model_version
        self.paths_per_side = paths_per_side
        self.checkpoint_mode = checkpoints is not None
        if self.checkpoint_mode:
            self.game, self.states = checkpoints
            self.replay = [dict(period_no=s["period"], offense_team_id=s["offense_team_id"],
                                start_type=s["start_type"]) for s in self.states]
        else:
            self.game, self.replay = load_replay_snapshot(cache)
            self.states = replay_states(self.game, self.replay)
        self.bridge, self.token = bridge, token
        self.send, self.receive = send, receive
        self.requests = {}
        self.lock = Lock()

    def snapshot(self):
        return dict(game=self.game, states=self.states,
                    replay=[{key: row.get(key) for key in
                             ("period_no", "offense_team_id", "start_type", "end_type",
                              "offense_points", "duration_seconds")}
                            for row in self.replay],
                    model_version=self.model_version, paths_per_side=self.paths_per_side,
                    service_connected=bool(self.bridge), checkpoint_mode=self.checkpoint_mode)

    def submit_forecast(self, payload):
        if not self.bridge:
            raise ConnectionError("Set GAME_MONITOR_SERVICE_URL to the active EMR Bridge")
        try:
            index = int(payload["state_index"])
        except (KeyError, TypeError, ValueError) as error:
            raise ValueError("state_index must be a confirmed possession") from error
        if index < 0 or index >= len(self.replay):
            raise ValueError("state_index must be a confirmed possession")
        scenario = validated_scenario(payload.get("scenario"), self.game, index)
        if self.checkpoint_mode and scenario and scenario["activation_index"] != index:
            raise ValueError("Submit a new scenario at each checkpoint")
        request = build_forecast_request(self.game, self.states[index], scenario,
                                         self.model_version, self.replay)
        request_id = uuid4().hex
        acknowledgment = self.send(self.bridge, self.token,
                                   {**request, "request_id": request_id})
        if acknowledgment.get("request_id") != request_id:
            raise ConnectionError("Monitor acknowledged a different request")
        with self.lock:
            self.requests = {key: value for key, value in self.requests.items()
                             if time.monotonic() - value["created"] < 3600}
            self.requests[request_id] = dict(index=index, created=time.monotonic())
        return dict(request_id=request_id, state_index=index,
                    scenario_active="weights" in request, status="pending")

    def forecast(self, request_id):
        with self.lock:
            owner = self.requests.get(request_id)
        if owner is None:
            raise ValueError("Unknown forecast request")
        response = self.receive(self.bridge, self.token)
        if (response.get("request_id") != request_id
                or response.get("state_index") != owner["index"]
                or response.get("game_id") != self.game["game_id"]
                or response.get("model_version") != self.model_version):
            return dict(status="pending", request_id=request_id,
                        state_index=owner["index"])
        return response

    def search_research(self, payload):
        from scripts.RAG import research_dashboard as rag
        question = str(payload.get("question", "")).strip()
        player = str(payload.get("player", "")).strip()
        kind = payload.get("kind", "All sources")
        method = payload.get("method", "semantic")
        if not question or len(question) > 500 or len(player) > 100:
            raise ValueError("Enter a question of 1–500 characters")
        if kind not in SOURCE_TYPES or method not in ("semantic", "keyword"):
            raise ValueError("Unknown research scope or search method")
        rows = research_rows()
        search = rag.semantic_search if method == "semantic" else rag.keyword_search
        hits = search(rows, question, player, kind)
        return dict(question=question, method=method, hits=[public_hit(row) for row in hits])

    def answer_research(self, payload):
        from scripts.RAG import research_dashboard as rag
        question = str(payload.get("question", "")).strip()
        ids = payload.get("hit_ids", [])
        if not question or len(question) > 500 or not isinstance(ids, list) or not 1 <= len(ids) <= 5:
            raise ValueError("Search for evidence before generating an answer")
        index = {str(row["id"]): row for row in research_rows()}
        hits = [index[str(hit_id)] for hit_id in ids if str(hit_id) in index]
        if len(hits) != len(ids):
            raise ValueError("One or more research passages are unavailable")
        return dict(answer=rag.answer_question(question, hits), hits=[public_hit(row) for row in hits])

    def source_document(self, chunk_id):
        from scripts.RAG import research_dashboard as rag
        document = rag.source_document(chunk_id)
        if not document:
            raise ValueError("The source version is missing from Atlas")
        return dict(title=document.get("title"), body_text=document.get("body_text", ""))


def make_handler(app, dist):
    class Handler(SimpleHTTPRequestHandler):
        def __init__(self, *args, **kwargs):
            super().__init__(*args, directory=str(dist), **kwargs)

        def send_json(self, code, value):
            body = json.dumps(value, ensure_ascii=False, default=str).encode("utf-8")
            self.send_response(code)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Cache-Control", "no-store")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self):
            route = urlsplit(self.path)
            try:
                if route.path == "/api/health":
                    return self.send_json(200, dict(status="ready", service_connected=bool(app.bridge)))
                if route.path == "/api/game":
                    return self.send_json(200, app.snapshot())
                if route.path.startswith("/api/forecast/"):
                    return self.send_json(200, app.forecast(route.path.rsplit("/", 1)[-1]))
                if route.path.startswith("/api/research/document"):
                    chunk_id = parse_qs(route.query).get("id", [""])[0]
                    return self.send_json(200, app.source_document(chunk_id))
                if route.path.startswith("/api/"):
                    return self.send_json(404, dict(error="Unknown API route"))
                self.path = route.path if (dist / route.path.lstrip("/")).is_file() else "/index.html"
                return super().do_GET()
            except (ValueError, FileNotFoundError) as error:
                return self.send_json(400, dict(error=str(error)))
            except ConnectionError as error:
                return self.send_json(503, dict(error=str(error)))
            except Exception:
                return self.send_json(500, dict(error="Request failed; check the local API log"))

        def do_POST(self):
            route = urlsplit(self.path).path
            try:
                length = int(self.headers.get("Content-Length", "0"))
                if length < 1 or length > 16384:
                    raise ValueError("Request body must be 1–16384 bytes")
                payload = json.loads(self.rfile.read(length))
                if not isinstance(payload, dict):
                    raise ValueError("Request body must be an object")
                routes = {
                    "/api/forecast": app.submit_forecast,
                    "/api/research/search": app.search_research,
                    "/api/research/answer": app.answer_research,
                }
                if route not in routes:
                    return self.send_json(404, dict(error="Unknown API route"))
                return self.send_json(200, routes[route](payload))
            except (ValueError, KeyError, TypeError) as error:
                return self.send_json(400, dict(error=str(error)))
            except ConnectionError as error:
                return self.send_json(503, dict(error=str(error)))
            except Exception:
                return self.send_json(500, dict(error="Request failed; check the local API log"))

    return Handler


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8600)
    parser.add_argument("--cache", type=Path, default=Path(".local/emr-monitor-replay"))
    parser.add_argument("--dist", type=Path, default=Path("web/game-desk/dist"))
    engine = parser.add_mutually_exclusive_group()
    engine.add_argument("--bridge")
    engine.add_argument("--context-warehouse", type=Path,
                        help="Opt in to local context KNN from a frozen Parquet warehouse")
    engine.add_argument("--context-model", type=Path,
                        help="Use a local context KNN model directory instead of the EMR bridge")
    engine.add_argument("--calibration-study", type=Path,
                        help="Use a prepared local V5 checkpoint replay and its development history")
    parser.add_argument("--aws-profile")
    args = parser.parse_args()
    if args.host not in ("127.0.0.1", "localhost", "::1"):
        raise ValueError("The local API must bind to loopback only")
    if args.aws_profile:
        os.environ["AWS_PROFILE"] = args.aws_profile
    dist = args.dist.resolve()
    if not (dist / "index.html").is_file():
        raise FileNotFoundError("Build the React app first: npm --prefix web/game-desk run build")
    local = None
    if args.calibration_study:
        from scripts.game_monitor.calibration_forecast import LocalCalibrationService
        local = LocalCalibrationService(args.calibration_study)
        app = GameDeskAPI(None, "local-calibration", send=local.send, receive=local.receive,
                          model_version=local.version, paths_per_side=local.paths,
                          checkpoints=(local.game, local.states))
    elif args.context_warehouse or args.context_model:
        from scripts.game_monitor.context_forecast import LocalContextService
        game, _ = load_replay_snapshot(args.cache)
        if args.context_model:
            local = LocalContextService.from_artifact(game, args.context_model)
        else:
            local = LocalContextService.from_warehouse(game, args.context_warehouse)
        app = GameDeskAPI(args.cache, "local-context", send=local.send, receive=local.receive,
                          model_version=local.version, paths_per_side=local.paths)
    else:
        bridge_path = args.cache / "bridge.txt"
        bridge = args.bridge or os.environ.get("GAME_MONITOR_SERVICE_URL") or (
            bridge_path.read_text(encoding="utf-8").strip() if bridge_path.exists() else "")
        app = GameDeskAPI(args.cache, bridge, os.environ.get("GAME_MONITOR_API_TOKEN", ""))
    try:
        with ThreadingHTTPServer((args.host, args.port), make_handler(app, dist)) as server:
            print(f"Trader Console: http://{args.host}:{args.port} ({app.model_version})", flush=True)
            server.serve_forever()
    finally:
        if local:
            local.close()


if __name__ == "__main__":
    main()
