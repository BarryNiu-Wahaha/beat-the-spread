"""Evaluate matched forecasts. Resample games, keeping their starts together."""
import numpy as np
import pandas as pd

from scripts.simulation.path_calibration import COVERAGES, OUTCOMES, path_weights, score_paths
from scripts.warehouse.prepare_calibration import PLAN

LEVELS = {f"{name}_coverage{k}": k / 100 for name in OUTCOMES for k in COVERAGES}
METRICS = ["joint_crps", "margin_crps", "total_crps", "margin_mae", "total_mae", "brier",
           "log_loss", *LEVELS, *[k.replace("coverage", "width") for k in LEVELS], "ess"]


def score(cases, mapping=None):
    rows = []
    for case in cases:
        paths, checkpoint = case["paths"], case["checkpoint"]
        weights = path_weights(paths, checkpoint, mapping)
        metrics = score_paths(paths, case["actual"], weights)
        rows.append(dict(game_id=case["game_id"], checkpoint=checkpoint, **metrics))
    frame = pd.DataFrame(rows)
    if (frame.empty or frame.duplicated(["game_id", "checkpoint"]).any()
            or not np.isfinite(frame[METRICS]).all().all()):
        raise ValueError("Missing, duplicate or invalid forecasts")
    return frame


def coverage_gap(frame):
    return (frame[list(LEVELS)].mean() - pd.Series(LEVELS)).abs().mean()


def by_game(frame):
    return frame.groupby("game_id")[METRICS].mean()


def averages(frame):
    games = by_game(frame)
    return dict(**games.mean().to_dict(), coverage_gap=float(coverage_gap(games)),
                min_path_ess=float(frame.ess.min()))


def reliability(frame):
    bins = pd.cut(frame.win_prob, np.linspace(0, 1, 6), include_lowest=True, labels=False)
    rows = []
    for b, group in frame.groupby(bins):
        rows.append(dict(bin=int(b), starts=len(group), games=group.game_id.nunique(),
                         forecast=float(group.win_prob.mean()), observed=float(group.home_win.mean())))
    return rows


def contrast(first, reference):
    keys = ["game_id", "checkpoint"]
    if not first.set_index(keys).sort_index().index.equals(reference.set_index(keys).sort_index().index):
        raise ValueError("Forecast starts do not match")
    a, b = by_game(first), by_game(reference)
    delta = a - b
    rng = np.random.default_rng(PLAN["seed"])
    samples = rng.integers(len(a), size=(PLAN["bootstrap_draws"], len(a)))

    def estimate(value, draws):
        if len(a) < 2:
            return [float(value), None, None]
        return [float(value), *np.quantile(draws, [.025, .975]).tolist()]

    result = {}
    for name, values in delta.items():
        result[name] = estimate(values.mean(), values.to_numpy()[samples].mean(axis=1))

    def bootstrap_gap(data):
        gaps = []
        for column, target in LEVELS.items():
            rates = data[column].to_numpy()[samples].mean(axis=1)
            gaps.append(np.abs(rates - target))
        return np.mean(gaps, axis=0)

    result["coverage_gap"] = estimate(coverage_gap(a) - coverage_gap(b), bootstrap_gap(a) - bootstrap_gap(b))
    return result


def summarize(arms, comparisons):
    first = next(iter(arms.values()))
    summary = dict(games=first.game_id.nunique(), starts=len(first), means={}, differences={},
                   reliability={}, by_checkpoint={})
    for label, frame in arms.items():
        summary["means"][label] = averages(frame)
        summary["reliability"][label] = reliability(frame)
        for name, group in frame.groupby("checkpoint"):
            summary["by_checkpoint"].setdefault(name, {})[label] = averages(group)
    for label, reference in comparisons:
        summary["differences"][label + "_minus_" + reference] = contrast(arms[label], arms[reference])
    return summary


def four_arm_trial(base, adjusted, changed, mapping):
    """Compare the exact same judgments with and without the frozen calibration."""
    if len(base) != len(adjusted) or len(base) != len(changed):
        raise ValueError("An unrecorded decision cannot count as a pass")
    for a, c, active in zip(base, adjusted, changed, strict=True):
        if (any(a[k] != c[k] for k in ("game_id", "checkpoint", "seq"))
                or not np.array_equal(a["actual"], c["actual"])
                or a["paths"].shape != c["paths"].shape):
            raise ValueError("Unmatched baseline and intervention")
        if not active and not np.array_equal(a["paths"], c["paths"]):
            raise ValueError("A pass must preserve the exact baseline paths")
    arms = dict(A=score(base), B=score(base, mapping), C=score(adjusted), D=score(adjusted, mapping))
    result = summarize(arms, [("B", "A"), ("C", "A"), ("D", "B"), ("D", "C"), ("D", "A")])
    result["adjusted"] = int(sum(changed))
    result["passes"] = len(changed) - result["adjusted"]
    if any(changed):
        result["adjusted_only"] = {k: averages(frame.loc[changed]) for k, frame in arms.items()}
    return result
