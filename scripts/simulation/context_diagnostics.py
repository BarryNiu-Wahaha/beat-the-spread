"""Audit the frozen feature choice on validation games, without revisiting test outcomes."""
import argparse
import json
from pathlib import Path

import numpy as np
import pandas as pd

from scripts.simulation.context_data import read_split
from scripts.simulation.context_knn import ContextIndex, cell_key, outcome_codes
from scripts.simulation.context_artifact import LOCK, load_index
from scripts.simulation.evaluate_context import validate_lock
from scripts.simulation.select_context import CANDIDATES, score_game


def feature_contrasts(scores, spec):
    """Paired validation contrasts are descriptive after searching the grid."""
    winner = (spec["k"], tuple(spec["features"]))
    rng = np.random.default_rng(42)
    ids = rng.integers(len(scores), size=(5000, len(scores)))
    result = []
    for i, (k, group) in enumerate(CANDIDATES):
        diff = scores[:, CANDIDATES.index(winner)] - scores[:, i]
        low, high = np.quantile(diff[ids].mean(axis=1), [.025, .975])
        result.append(dict(k=k, features="+".join(group) or "none",
                           brier=scores[:, i].mean(), selected_minus_candidate=diff.mean(),
                           low=low, high=high, wins=int((diff < 0).sum())))
    return pd.DataFrame(result).sort_values("brier")


def check_portable_model(index, portable, validation, lock):
    """Verify analytic distributions and form diagnostics by observed start type."""
    spec = lock["selected"]
    records = []
    for row in validation.itertuples():
        clock = row.start_seconds_remaining
        if clock <= 0:
            continue
        key = cell_key(row.period_no, clock, row.start_margin_offense, row.start_type)
        args = spec["features"], row.offense_team_id, row.defense_team_id, row.is_home_offense
        p = index.probabilities(key, clock, spec["k"], index.ratios(*args))
        restored = portable.probabilities(key, clock, spec["k"], portable.ratios(*args))
        if not np.allclose(p, restored, atol=1e-12, rtol=0) or not np.isclose(p.sum(), 1):
            raise ValueError("Model export changed a validation distribution")
        target = outcome_codes(row.offense_points, row.duration_seconds)
        cells = index.nearest(key, spec["k"])
        records.append(dict(start=row.start_type, game_id=row.game_id, duration=row.duration_seconds,
                            points=row.offense_points, brier=1 + p.dot(p) - 2 * p[target],
                            same_start=cells[0][0][-1] == row.start_type,
                            p_score=1 - p[:5].sum(), scored=row.offense_points > 0))
    return pd.DataFrame(records).groupby("start").agg(
        n=("game_id", "size"), games=("game_id", "nunique"), mean_points=("points", "mean"),
        seconds=("duration", "mean"), median_seconds=("duration", "median"),
        closest_start_match=("same_start", "mean"), predicted_score_rate=("p_score", "mean"),
        observed_score_rate=("scored", "mean"), brier=("brier", "mean"))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--warehouse", required=True)
    parser.add_argument("--model", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    lock = json.loads(LOCK.read_text(encoding="utf-8"))
    training, _ = read_split(args.warehouse, "train")
    validate_lock(lock, training)
    validation, _ = read_split(args.warehouse, "validation")
    groups = validation.groupby("game_id")
    if sorted(groups.groups) != lock["validation_game_ids"]:
        raise ValueError("Validation membership changed")
    index = ContextIndex(training)
    scores = np.stack([score_game(index, rows, CANDIDATES) for _, rows in groups])
    contrasts = feature_contrasts(scores, lock["selected"])
    for row, ref in zip(contrasts.itertuples(), lock["validation_grid"], strict=True):
        if (row.k != ref["k"] or row.features != ("+".join(ref["features"]) or "none")
                or abs(row.brier - ref["joint_brier"]) > 1e-12):
            raise ValueError("Validation grid changed")
    print("All validation scores agree with selection lock", flush=True)
    starts = check_portable_model(index, load_index(args.model, lock), validation, lock)
    args.output.mkdir(parents=True, exist_ok=False)
    starts.to_csv(args.output / "starts.csv", float_format="%.8f")
    contrasts.to_csv(args.output / "features.csv", index=False, float_format="%.8f")
    print(starts.to_string())
    print(contrasts.head(12).to_string(index=False))


if __name__ == "__main__":
    main()
