"""Select the possession retrieval specification using only the validation window."""
import argparse
from hashlib import sha256
import json
from pathlib import Path

import numpy as np
import pandas as pd

from scripts.simulation.context_data import read_split, KEY, OUTCOMES, CUTOFF, TEST_START
from scripts.simulation.context_knn import ContextIndex, PROFILE_SETS, cell_key, outcome_codes

COUNTS = (1, 3, 7)
CANDIDATES = [(k, features) for k in COUNTS for features in PROFILE_SETS]


def fingerprint(training):
    columns = KEY + OUTCOMES + ["game_date", "offense_team_id", "defense_team_id",
                                "is_home_offense", "start_seconds_remaining", "start_margin_offense",
                                "start_type", "mass", "rule_version"]
    hashes = pd.util.hash_pandas_object(training[columns], index=False)
    return sha256(hashes.to_numpy().tobytes()).hexdigest()


def score_game(index, rows, candidates):
    """Average the joint Brier score across positive-clock starts of one game."""
    rows = rows.loc[rows.start_seconds_remaining > 0]
    targets = outcome_codes(rows.offense_points.to_numpy(), rows.duration_seconds.to_numpy())
    result = np.zeros(len(candidates))
    multipliers = {}
    for row, target in zip(rows.itertuples(), targets):
        team = row.offense_team_id
        query = cell_key(row.period_no, row.start_seconds_remaining,
                         row.start_margin_offense, row.start_type)
        if team not in multipliers:
            multipliers[team] = np.stack([index.ratios(features, team, row.defense_team_id,
                                                       row.is_home_offense)
                                          for _, features in candidates])
        for k in {pair[0] for pair in candidates}:
            ids = [i for i, pair in enumerate(candidates) if pair[0] == k]
            probabilities = index.probabilities(query, row.start_seconds_remaining,
                                                k, multipliers[team][ids])
            result[ids] += 1 + np.square(probabilities).sum(axis=1) - 2 * probabilities[:, target]
    return result / len(rows)


def select(index, validation):
    by_game = {gid: score_game(index, rows, CANDIDATES)
               for gid, rows in validation.groupby("game_id")}
    scores = np.stack(list(by_game.values())).mean(axis=0)
    ranking = [dict(k=k, features=list(features), joint_brier=float(score))
               for (k, features), score in zip(CANDIDATES, scores)]
    ranking.sort(key=lambda r: (r["joint_brier"], len(r["features"]), r["k"], r["features"]))
    return ranking, sorted(by_game)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--warehouse", required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    training, train_stats = read_split(args.warehouse, "train")
    validation, val_stats = read_split(args.warehouse, "validation")
    print("Training and validation rows:", len(training), len(validation), flush=True)
    index = ContextIndex(training)
    ranking, games = select(index, validation)
    lock = dict(version="context_knn_v2", training_cutoff=CUTOFF, test_start=TEST_START,
                training_sha256=fingerprint(training), training=train_stats, validation=val_stats,
                eligible_cells=len(index.cells), validation_game_ids=games,
                positive_clock_starts=int(validation.start_seconds_remaining.gt(0).sum()),
                selection="minimum equal-game joint Brier; ties: fewer profiles, lower k, names",
                validation_grid=ranking, selected=ranking[0],
                evaluation={"paths": 500, "seed": 20261215, "bootstrap_draws": 5000,
                            "primary": "mean of final margin and total CRPS",
                            "checkpoints": "first confirmed start of each regulation quarter",
                            "references": ["conditional", "standardized_knn_3"]})
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with args.output.open("x", encoding="utf-8") as out:
        json.dump(lock, out, indent=2, allow_nan=False)
        out.write("\n")
    print(ranking[:3])


if __name__ == "__main__":
    main()
