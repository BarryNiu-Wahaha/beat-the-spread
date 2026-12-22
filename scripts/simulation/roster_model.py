"""v4 research sampler. One instance per matchup, driven by the existing Monte Carlo loop."""
import numpy as np

from scripts.simulation.emr_simulation_engine import run_paths
from scripts.simulation.endgame_context import EndgameModel
from scripts.simulation.feature_history import SPEC
from scripts.simulation.roster_history import state_levels


SELECTED = ["clock_detail", "quarter", "previous_duration", "late_pressure", "leader_on"]


class RosterModel:
    """Use the observed lineup for one draw. Later states come from the sampled path."""
    def __init__(self, index, home, away, rules, team_factors, effects):
        if list(effects) not in ([], SELECTED):
            raise ValueError("Expected the team-only comparison or the frozen roster model")
        self.index = index
        self.home, self.away = home, away
        self.ft = {int(k): v for k, v in rules["ft"].items()}
        self.timeout = {int(k): np.asarray(v) for k, v in rules["timeout"].items()}
        self.team_factors = team_factors
        self.effects = effects
        self.modes = {}

    def reset(self, state):
        self.period = state["period"]
        self.flag = state["after_timeout"]
        self.previous = state["previous_seconds"]
        self.leader = state["leader_on"]

    def candidates(self, team, period, clock, margin, start_type):
        if period != self.period:
            self.period, self.flag, self.previous, self.leader = period, 0, -1, -1
        levels = ()
        if self.effects:
            quarter, duration, _, pressure, detail = state_levels(period, clock, margin, 0, self.previous)
            levels = (detail, quarter, duration, pressure, self.leader)
        identity = (self.flag, levels)
        if identity not in self.modes:
            model = EndgameModel(self.index, self.home, self.away, SPEC["features"], SPEC["k"], self.ft)
            adjustment = self.timeout[self.flag].copy()
            for name, level in zip(self.effects, levels, strict=True):
                adjustment *= self.effects[name].get(level, 1.)
            for t in (self.home, self.away):
                model.ratios[t] *= np.clip(adjustment, *SPEC["joint_bounds"]) * self.team_factors[t]
            self.modes[identity] = model
        self.active = self.modes[identity]
        return self.active.candidates(team, period, clock, margin, start_type)

    def draw(self, rng, key, pool, weights):
        row, ess = self.active.draw(rng, key, pool, weights)
        self.flag = row["timeout_during"]
        self.previous = row["duration_seconds"]
        self.leader = -1
        return row, ess

    def simulate(self, state, weights, team_id, seed, path_ids, active_possessions=None, *,
                 diagnostic_possessions=None):
        paths = []
        for i in path_ids:
            self.reset(state)
            paths.extend(run_paths(self, state, weights, team_id, seed, [i], active_possessions,
                                   diagnostic_possessions))
        return paths
