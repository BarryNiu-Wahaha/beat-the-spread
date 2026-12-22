"""Calibrate probabilities on existing pairs of final margin and total. No synthetic scores."""
import numpy as np

from scripts.warehouse.prepare_calibration import PLAN

EDGES = np.asarray(PLAN["edges"])
OUTCOMES = ("margin", "total")
COVERAGES = (50, 80, 90)


def rank_mass(draws, actual):
    """Distribute a realized score over its tied rank interval, including the two tails."""
    left = np.mean(draws < actual)
    right = np.mean(draws <= actual)
    if left == right:
        bucket = min(np.searchsorted(EDGES, left, side="right") - 1, len(EDGES) - 2)
        result = np.zeros(len(EDGES) - 1)
        result[bucket] = 1.
        return result
    overlap = np.minimum(EDGES[1:], right) - np.maximum(EDGES[:-1], left)
    return np.maximum(0., overlap) / (right - left)


def fit_map(cases, method):
    """Shrink realized rank frequencies toward a uniform distribution on [0, 1]."""
    if method not in PLAN["candidates"]:
        raise ValueError("Unknown calibration method")
    grouping, shape, target = method.split("_")
    stages = PLAN["checkpoints"] if grouping == "stage" else ["all"]
    mapping = {}
    for stage in stages:
        rows = [case for case in cases if stage == "all" or case["checkpoint"] == stage]
        games = {case["game_id"] for case in rows}
        keys = {(case["game_id"], case["checkpoint"]) for case in rows}
        n = len(games)
        expected = n * (len(PLAN["checkpoints"]) if stage == "all" else 1)
        if (not n or len(keys) != expected or len(rows) != expected
                or any(case["arm"] != "A" for case in rows)):
            raise ValueError("Calibration needs complete baseline games")
        mapping[stage] = {}
        for axis, name in enumerate(OUTCOMES):
            if target == "total" and name == "margin":
                continue
            hist = [rank_mass(row["paths"][:, axis], row["actual"][axis]) for row in rows]
            freq = np.mean(hist, axis=0)
            if shape == "symmetric":
                freq = (freq + freq[::-1]) / 2
            prior = PLAN["prior_games"]
            mass = (n * freq + prior * np.diff(EDGES)) / (n + prior)
            cdf = np.r_[0., np.cumsum(mass)]
            cdf[-1] = 1.
            mapping[stage][name] = cdf.tolist()
    return mapping


def rank_factors(values, cdf):
    """Every occurrence of a tied score gets the same share of its calibrated probability."""
    _, inverse, counts = np.unique(values, return_inverse=True, return_counts=True)
    boundaries = np.r_[0., np.cumsum(counts)] / len(values)
    mass = np.diff(np.interp(boundaries, EDGES, cdf))
    return (mass * len(values) / counts)[inverse]


def path_weights(paths, checkpoint, mapping=None):
    """One probability per legal score pair, also used for win probability."""
    if checkpoint not in PLAN["checkpoints"] or paths.ndim != 2 or paths.shape[1] != 2 or len(paths) == 0:
        raise ValueError("Invalid checkpoint or shape")
    weights = np.ones(len(paths))
    if mapping is not None:
        table = mapping["all"] if "all" in mapping else mapping[checkpoint]
        for axis, outcome in enumerate(OUTCOMES):
            if outcome in table:
                weights *= rank_factors(paths[:, axis], table[outcome])
        weights = np.clip(weights, *PLAN["weight_bounds"])
    if not np.all(np.isfinite(weights) & (weights > 0)):
        raise ValueError("Invalid path weights")
    return weights / weights.sum()


def distribution(values, weights):
    order = np.argsort(values, kind="stable")
    x = values[order].astype(float)
    w = weights[order]
    cdf = w.cumsum()
    cdf[-1] = 1.
    return x, w, cdf


def central_interval(x, cdf, level):
    tail = (1 - level / 100) / 2
    # Use the inverse empirical CDF and include both integer endpoints.
    lo, hi = np.searchsorted(cdf, [tail - 1e-12, 1 - tail - 1e-12])
    return x[lo], x[hi]


def score_paths(paths, actual, weights):
    """Weighted CRPS uses sorted values to avoid a matrix of all draw pairs."""
    if (not np.isclose(weights.sum(), 1.) or np.any(weights < 0) or len(paths) != len(weights)
            or not np.isfinite(paths).all() or not np.isfinite(actual).all()):
        raise ValueError("Invalid distribution")
    win = float(weights[paths[:, 0] > 0].sum().clip(0., 1.))
    home_win = int(actual[0] > 0)
    prob = np.clip(win, 1e-6, 1 - 1e-6)
    result = dict(win_prob=win, home_win=home_win, brier=(win - home_win) ** 2,
                  log_loss=-np.log(prob if home_win else 1 - prob), ess=1. / weights.dot(weights))
    for axis, name in enumerate(OUTCOMES):
        x, w, cdf = distribution(paths[:, axis], weights)
        distance = w.dot(np.abs(x - actual[axis]))
        spread = (w * (2 * cdf - w - 1)).dot(x)
        result[name + "_crps"] = distance - spread
        result[name + "_mae"] = abs(x.dot(w) - actual[axis])
        for level in COVERAGES:
            lo, hi = central_interval(x, cdf, level)
            result[f"{name}_coverage{level}"] = float(lo <= actual[axis] <= hi)
            result[f"{name}_width{level}"] = hi - lo
    result["joint_crps"] = (result["margin_crps"] + result["total_crps"]) / 2
    return result
