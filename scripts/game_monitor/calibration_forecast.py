"""Serve the four registered V5 checkpoints in a historical Trader Console replay."""
import argparse
from hashlib import sha256
import json
from pathlib import Path

import numpy as np

from scripts.game_monitor.emr_monitor_service import MonitorCoordinator
from scripts.simulation.calibrate_forecasts import read_cases, write_json
from scripts.simulation.calibration_replay import history, load_season, locked_map, tasks_for_season
from scripts.simulation.emr_simulation_engine import FEATURES
from scripts.simulation.feature_model import fit
from scripts.simulation.path_calibration import central_interval, distribution, path_weights
from scripts.simulation.roster_history import fingerprint
from scripts.simulation.roster_model import RosterModel
from scripts.warehouse.prepare_calibration import PLAN
from scripts.warehouse.verify_possession_features import read


def path_digest(pairs):
    return sha256(np.ascontiguousarray(pairs, dtype="<i2").tobytes()).hexdigest()


def prepare(root, warehouse, events):
    """Choose by date and ID alone. Export no final scores or unobserved events."""
    dev, panel = root / "dev", root / "test"
    lock = locked_map(dev)
    first = load_season(panel, PLAN["test"]).sort_values(["game_date", "game_id", "seq"]).iloc[0]
    gid = str(first.game_id)
    tasks, _ = tasks_for_season(dev, panel, PLAN["test"], warehouse, events)
    (_, factors, starts, _), = [task for task in tasks if task[0] == gid]
    digests = {(case["checkpoint"], case["seq"]): path_digest(case["paths"])
               for case in read_cases(root, "test") if case["game_id"] == gid and case["arm"] == "A"}
    teams = read(warehouse / "dim_team", columns=["team_id", "full_name"]).set_index("team_id")
    if not teams.index.is_unique:
        raise ValueError("Duplicate team key")
    home, away = int(first.home_team_id), int(first.away_team_id)
    game = dict(game_id=gid, game_date=first.game_date.date().isoformat(),
                home_team_id=home, away_team_id=away, home_name=teams.loc[home, "full_name"],
                away_name=teams.loc[away, "full_name"])
    replay = dict(game=game, lock=fingerprint(lock),
                  factors={str(team): values.tolist() for team, values in factors.items()},
                  starts=[dict(label=label, seq=seq, state=state, baseline=digests[label, seq])
                          for label, seq, state in starts])
    write_json(root / "console.json", dict(replay=replay, sha256=fingerprint(replay)))
    print(game, [(s["label"], s["seq"], s["state"]["clock"]) for s in replay["starts"]])


def weighted_summary(outcomes, pairs, weights, spread):
    """Keep each score pair intact. Event rates use weighted completed possessions."""
    if len(outcomes) != len(pairs) or len(weights) != len(pairs) or not np.isclose(weights.sum(), 1.):
        raise ValueError("Inconsistent path counts or probability mass")
    margin = pairs[:, 0]
    def probability(mask):
        return float(np.clip(weights[mask].sum(), 0., 1.))

    result = dict(runs=len(outcomes), win_prob_home=probability(margin > 0),
                  cover_prob_home=probability(margin + spread > 0),
                  push_prob_home=probability(margin + spread == 0),
                  path_ess=float(1 / weights.dot(weights)),
                  min_effective_sample_size=float(min(r["min_effective_sample_size"] for r in outcomes)))
    for axis, name in enumerate(("margin", "total")):
        values = pairs[:, axis]
        x, _, cdf = distribution(values, weights)
        lo, hi = central_interval(x, cdf, 80)
        result[name + "_p10"], result[name + "_p90"] = int(lo), int(hi)
        result[name + "_mean"] = float(weights.dot(values))
        bins = values // 5 * 5
        result[name + "_histogram"] = {int(b): probability(bins == b) for b in np.unique(bins)}
    counts = [row["sampled_target_possessions"] for row in outcomes]
    result["sampled_target_possessions"] = sum(counts)
    denominator = float(weights.dot(counts))
    result["sampled_rates"] = {
        name: float(weights.dot([row["sampled_feature_counts"].get(name, 0) for row in outcomes])
                    / denominator) if denominator else 0. for name in FEATURES}
    seconds = [row["sampled_duration_seconds"] for row in outcomes]
    result["sampled_mean_duration"] = float(weights.dot(seconds) / denominator) if denominator else 0.
    return result


class LocalCalibrationService:
    """Replay a verified V5 start. Only forecasts use the observed prefix at that start."""
    version = PLAN["version"]
    paths = PLAN["paths"]

    def __init__(self, root):
        lock = locked_map(root / "dev")
        artifact = json.loads((root / "console.json").read_text(encoding="utf-8"))
        replay = artifact["replay"]
        if (artifact["sha256"] != fingerprint(replay) or replay["lock"] != fingerprint(lock)
                or [s["label"] for s in replay["starts"]] != PLAN["checkpoints"]
                or not lock["passed_validation"] or replay["game"]["game_date"] >= PLAN["blind_from"]):
            raise ValueError("Replay does not match the V5 lock and registered starts")
        self.game = replay["game"]
        self.starts = replay["starts"]
        self.states = [dict(s["state"], index=i, feed_elapsed=720*s["state"]["period"] - s["state"]["clock"])
                       for i, s in enumerate(self.starts)]
        self.factors = {int(t): np.asarray(a) for t, a in replay["factors"].items()}
        self.mapping = lock["mapping"]
        self.index, self.rules = fit(history(root / "dev", PLAN["test"]))
        self.coordinator = MonitorCoordinator(self.run)

    def run(self, request):
        i = request["state_index"]
        if (request["game_id"] != self.game["game_id"] or request["model_version"] != self.version
                or not 0 <= i < len(self.starts) or request["state"]["index"] != i
                or any(self.states[i][k] != v for k, v in request["state"].items())):
            raise ValueError("Request does not match this replay checkpoint")
        entry = self.starts[i]
        state, label = entry["state"], entry["label"]
        seed = f"calibration-v5:{PLAN['seed']}:{self.game['game_id']}:{entry['seq']}"
        result = dict(seed=seed, paths_per_side=self.paths, checkpoint=label)
        sides = {"baseline": {}}
        if "weights" in request:
            sides["scenario"] = {k: v for k, v in request["weights"].items() if v != 1}
        horizon = request.get("active_possessions")
        for side, adjustments in sides.items():
            model = RosterModel(self.index, state["home_team_id"], state["away_team_id"],
                                self.rules, self.factors, {})
            outcomes = []
            for first in range(0, self.paths, 32):
                if self.coordinator.snapshot()["revision"] != request["revision"]:
                    return None
                ids = range(first, min(first + 32, self.paths))
                outcomes.extend(model.simulate(state, adjustments, request["team_id"], seed, ids,
                                               horizon, diagnostic_possessions=horizon))
            pairs = np.array([(r["margin"], r["total"]) for r in outcomes], dtype=np.int16)
            if not adjustments and path_digest(pairs) != entry["baseline"]:
                raise ValueError("Baseline paths differ from the frozen V5 run")
            for prefix, mapping in (("raw_", None), ("", self.mapping)):
                weights = path_weights(pairs, label, mapping)
                result[prefix + side] = weighted_summary(outcomes, pairs, weights, request["spread"])
        return result

    def send(self, bridge, token, payload):
        return self.coordinator.submit(payload)

    def receive(self, bridge, token):
        return dict(self.coordinator.snapshot(), game_id=self.game["game_id"], model_version=self.version)

    def close(self):
        self.coordinator.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("root", "warehouse", "events"):
        parser.add_argument("--" + name, type=Path, required=True)
    prepare(**vars(parser.parse_args()))
