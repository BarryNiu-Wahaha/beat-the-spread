"""Build both existing samplers from one frozen recency-weighted history.

This matches the Spark bucket definitions with a common as-of date and no
target-game team boost, to compare retrieval under identical input weights.
"""
from functools import lru_cache

import numpy as np

from scripts.simulation.context_data import OUTCOMES
from scripts.simulation.context_knn import BINS, outcome_codes
from scripts.simulation.emr_simulation_engine import CompactModel, _margin_bin
from scripts.simulation.knn_state_model import KnnStateModel


def aggregate(training):
    data = training[OUTCOMES + ["start_type", "mass"]].copy()
    data["team_id"] = training.offense_team_id
    data["period_key"] = training.period_no.clip(upper=5)
    data["time_bin"] = training.start_seconds_remaining // 180
    data["margin_bin"] = training.start_margin_offense.map(_margin_bin)
    data["squared"] = data.mass ** 2
    levels = {
        "team": ["team_id", "period_key", "time_bin", "margin_bin", "start_type"],
        "state": ["period_key", "time_bin", "margin_bin", "start_type"],
        "time": ["period_key", "time_bin", "start_type"],
        "start": ["period_key", "start_type"],
        "period": ["period_key"],
        "all": [],
    }
    for level, keys in levels.items():
        table = data.groupby(keys + OUTCOMES, as_index=False).agg(
            sample_count=("mass", "size"), base_mass=("mass", "sum"),
            base_mass_sq=("squared", "sum"))
        for values in table.itertuples(index=False, name=None):
            yield dict(zip(table.columns, values), group_type=level)


def references(training):
    knn = KnnStateModel(aggregate(training), k=3, standardize=True)
    # Both implementations read identical groups. Share those and the CDF cache.
    conditional = CompactModel.__new__(CompactModel)
    conditional.groups = knn.groups
    conditional.baseline_ess = knn.baseline_ess
    conditional.cache = knn.cache
    return {"conditional": conditional, "standardized_knn_3": knn}


def analytic_scorer(model):
    """Exact next-step distribution of a legacy model including clock truncation."""
    @lru_cache(maxsize=4096)
    def cell_data(cell):
        rows = model.groups[cell]
        return (np.array([r["offense_points"] for r in rows]),
                np.array([r["duration_seconds"] for r in rows]),
                np.array([r["base_mass"] for r in rows]))

    @lru_cache(maxsize=32000)
    def distribution(key, clock):
        cells = model.neighbors[("team", *key[1:])] if key[0] == "knn" else [(key, 1.)]
        mass = np.zeros(BINS)
        for cell, similarity in cells:
            points, seconds, weights = cell_data(cell)
            codes = outcome_codes(np.where(seconds <= clock, points, 0), np.minimum(seconds, clock))
            mass += similarity * np.bincount(codes, weights=weights, minlength=BINS)
        return mass / mass.sum()

    max_time = max(row["duration_seconds"] for row in model.groups[("all",)])

    def predict(row):
        key, _ = model.candidates(row.offense_team_id, row.period_no,
                                  row.start_seconds_remaining, row.start_margin_offense,
                                  row.start_type)
        return distribution(key, min(max_time, row.start_seconds_remaining))

    return predict
