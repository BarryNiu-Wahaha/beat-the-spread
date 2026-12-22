"""Frozen v3 sampler for historical evaluation and the optional Trader Console."""
import json

import numpy as np

from scripts.simulation.context_knn import ContextIndex
from scripts.simulation.emr_simulation_engine import run_paths
from scripts.simulation.endgame_context import EndgameModel, estimate_factors
from scripts.simulation.feature_history import PROTOCOL, SPEC, fit_effects, label_turnovers
from scripts.simulation.select_features import protocol_hash
from scripts.simulation.turnover_context import STEAL, UNMARKED

LOCK = PROTOCOL.with_name("possession_features_v3_lock.json")


def selection(directory=None):
    lock = json.loads(LOCK.read_text(encoding="utf-8"))
    if (lock["version"] != SPEC["version"] or lock["protocol_sha256"] != protocol_hash()
            or lock["selected"] != ["after_timeout"]):
        raise ValueError("This runtime requires the signed-margin, steal and timeout specification")
    if directory is not None:
        receipt = json.loads((directory / "receipt.json").read_text(encoding="utf-8"))
        if receipt["hashes"] != lock["etl_hashes"] or not (directory / "readback.json").is_file():
            raise ValueError("Expected the verified ETL inputs used for selection")
    return lock


def fit(training):
    """Refit the chosen feature only. No test outcomes or tuning here."""
    selection()
    labeled = label_turnovers(training)
    index = ContextIndex(labeled)
    for outcome, during in zip(index.outcomes, labeled.timeout_during, strict=True):
        outcome["timeout_during"] = int(during)
    effects = fit_effects(labeled, {"after_timeout": labeled.after_timeout.to_numpy()})
    rules = dict(ft=estimate_factors(training),
                 timeout={k: ratio.tolist() for k, ratio in effects["after_timeout"].items()})
    return index, rules


def with_observation(state, observed):
    """Read the current boundary only. Later states come from simulated outcomes."""
    start = state["start_type"]
    if start == "turnover":
        start = STEAL if observed["start_credit"] else UNMARKED
    return dict(state, start_type=start, after_timeout=int(observed["after_timeout"]))


class FeatureModel:
    """One model per request. Cache both timeout states and reset between paths."""
    def __init__(self, index, home, away, rules):
        self.modes = {}
        ft = {int(k): value for k, value in rules["ft"].items()}
        for flag, weights in rules["timeout"].items():
            sampler = EndgameModel(index, home, away, SPEC["features"], SPEC["k"], ft)
            adjustment = np.clip(weights, *SPEC["joint_bounds"])
            for team in (home, away):
                sampler.ratios[team] *= adjustment
            self.modes[int(flag)] = sampler

    def describe_start(self, state):
        flag = state["after_timeout"]
        description = self.modes[flag].describe_start(state)
        return dict(description, previous_possession_timeout=bool(flag))

    def candidates(self, team, period, clock, margin, start_type):
        if period != self.period:
            self.period, self.flag = period, 0
        return self.modes[self.flag].candidates(team, period, clock, margin, start_type)

    def draw(self, rng, key, pool, weights):
        row, ess = self.modes[self.flag].draw(rng, key, pool, weights)
        self.flag = row["timeout_during"]
        return row, ess

    def simulate(self, state, weights, team_id, seed, path_ids, active_possessions=None):
        paths = []
        for i in path_ids:
            self.period = state["period"]
            self.flag = state["after_timeout"]
            paths.extend(run_paths(self, state, weights, team_id, seed, [i], active_possessions))
        return paths
