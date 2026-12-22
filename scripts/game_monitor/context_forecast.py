"""Use the frozen study model for a local replay without sending bridge requests."""
from datetime import date
import json

from scripts.game_monitor.emr_monitor_service import MonitorCoordinator
from scripts.simulation.context_data import read_split
from scripts.simulation.context_artifact import LOCK, load_index
from scripts.simulation.context_knn import ContextIndex, ContextModel
from scripts.simulation.emr_simulation_engine import run_paths, summarize
from scripts.simulation.evaluate_context import validate_lock


class LocalContextService:
    def __init__(self, game, index, lock):
        if date.fromisoformat(game["game_date"]) < date.fromisoformat(lock["training_cutoff"]):
            raise ValueError("Replay predates the frozen training cutoff")
        self.game_id = game["game_id"]
        self.home = int(game["home_team_id"])
        self.away = int(game["away_team_id"])
        self.version = lock["version"]
        self.index = index
        self.spec = lock["selected"]
        self.paths = lock["evaluation"]["paths"]
        self.coordinator = MonitorCoordinator(self.run)

    @classmethod
    def from_artifact(cls, game, directory):
        lock = json.loads(LOCK.read_text(encoding="utf-8"))
        return cls(game, load_index(directory, lock), lock)

    @classmethod
    def from_warehouse(cls, game, warehouse):
        lock = json.loads(LOCK.read_text(encoding="utf-8"))
        training, _ = read_split(warehouse.resolve(), "train")
        validate_lock(lock, training)
        return cls(game, ContextIndex(training), lock)

    def run(self, request):
        state = request["state"]
        if (request["game_id"] != self.game_id or request["model_version"] != self.version
                or (state["home_team_id"], state["away_team_id"]) != (self.home, self.away)):
            raise ValueError("Request does not match local game and model")
        # Per-request caches bound memory as traders change the weights.
        model = ContextModel(self.index, self.home, self.away, self.spec["features"], self.spec["k"])
        result = dict(paths_per_side=self.paths, seed=request["seed"],
                      retrieval=model.describe_start(state))
        sides = {"baseline": {}}
        if "weights" in request:
            sides["scenario"] = request["weights"]
        for side, weights in sides.items():
            outcomes = []
            for first in range(0, self.paths, 32):
                if self.coordinator.snapshot()["revision"] != request["revision"]:
                    return None  # A newer state owns the response.
                ids = range(first, min(first + 32, self.paths))
                outcomes.extend(run_paths(model, state, weights, request["team_id"],
                                          request["seed"], ids, request.get("active_possessions")))
            result[side] = summarize(outcomes, request["spread"])
        return result

    def send(self, bridge, token, payload):
        return self.coordinator.submit(payload)

    def receive(self, bridge, token):
        return dict(self.coordinator.snapshot(), game_id=self.game_id, model_version=self.version)

    def close(self):
        self.coordinator.close()
