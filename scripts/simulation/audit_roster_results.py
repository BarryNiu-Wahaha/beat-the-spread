"""Decompose the locked forecasts without reselecting features or changing the sampler."""
import argparse
from hashlib import sha256
import json
from pathlib import Path

import numpy as np
import pandas as pd

from scripts.simulation.evaluate_roster import ARMS, paired_scores, path_summary, verify_lock
from scripts.simulation.roster_history import PLAN, fingerprint
from scripts.simulation.select_roster_features import Scores, interval, panel_digest


def losses(probabilities, codes):
    """Score points and time separately, plus an independent check of the joint Brier."""
    grid = probabilities.reshape(-1, 5, 5)
    points, time = np.divmod(codes, 5)
    return {
        "joint": np.square(probabilities - np.eye(25)[codes]).sum(axis=1),
        "points": np.square(grid.sum(axis=2) - np.eye(5)[points]).sum(axis=1),
        "duration": np.square(grid.sum(axis=1) - np.eye(5)[time]).sum(axis=1),
    }


def check_paths(folder, summary, games):
    """Recover the preselected game IDs and reconcile checkpoints with the source scores."""
    source = folder / "forecasts.csv"
    if sha256(source.read_bytes()).hexdigest() != summary["forecasts_sha256"]:
        raise ValueError("Path record digest changed")
    panel = pd.read_csv(source, dtype={"game_id": str})
    rank = lambda key: sha256(("roster-v4:" + key).encode()).digest()
    expected = sorted(games.game_id.unique(), key=rank)[:PLAN["path_games"]]
    if set(panel.game_id) != set(expected) or summary["skipped"]:
        raise ValueError("Unexpected games or skipped checkpoints in the recorded run")
    labels = {"q1_open", "q2_mid", "q3_open", "q4_late", "timeout"}
    if any(set(group.checkpoint) != labels for _, group in panel.groupby("game_id")):
        raise ValueError("Incomplete game")
    final = games.drop_duplicates("game_id").set_index("game_id").loc[panel.game_id]
    np.testing.assert_array_equal(panel.margin_actual, final.home_final - final.away_final)
    np.testing.assert_array_equal(panel.total_actual, final.home_final + final.away_final)
    np.testing.assert_allclose(panel.joint_crps, (panel.margin_crps + panel.total_crps) / 2)
    np.testing.assert_allclose(panel.brier, (panel.win_prob - (panel.margin_actual > 0)) ** 2)
    if path_summary(panel) != summary["path_results"]:
        raise ValueError("Reported path scores changed")
    unique = panel.drop_duplicates(["game_id", "seq", "engine"])
    return dict(paths=int(panel.paths.sum()), distinct_starts=len(unique) // len(ARMS),
                distinct_paths=int(unique.paths.sum()))


def batch_comparison(deltas):
    """Average scores across runs, preserving paired games and common random paths."""
    runs = np.asarray(deltas, dtype=float)
    if runs.ndim != 2 or len(runs) < 2 or runs.shape[1] == 0 or not np.isfinite(runs).all():
        raise ValueError("Expected multiple finite runs of matched games")
    per_game = runs.mean(axis=0)
    # Each game has its own seeds. Sum variances of paired contrasts before
    # scaling by the number of games to estimate noise in a single panel mean.
    noise = np.sqrt(runs.var(axis=0, ddof=1).sum()) / runs.shape[1]
    return dict(by_batch=runs.mean(axis=1).tolist(), single_batch_mc_se=float(noise),
                average=[float(per_game.mean()), *interval(per_game)])


def simulation_noise(folders):
    """Check two disjoint path replicates against the published 250-path run."""
    keys = ["game_id", "checkpoint", "engine", "seq", "paths", "margin_actual", "total_actual"]
    records, hashes = [], []
    for i, folder in enumerate(folders):
        meta = json.loads((folder / "summary.json").read_text())
        source = folder / "forecasts.csv"
        if meta.pop("supplemental_batch", 0) != i:
            raise ValueError("Unexpected path batch order")
        hashes.append(sha256(source.read_bytes()).hexdigest())
        if hashes[-1] != meta.pop("forecasts_sha256"):
            raise ValueError("Bad replicate digest")
        panel = pd.read_csv(source, dtype={"game_id": str}).sort_values(keys).reset_index(drop=True)
        if path_summary(panel) != meta.pop("path_results"):
            raise ValueError("Bad replicate summary")
        if not i:
            primary = meta
        elif primary != meta or not panel[keys].equals(records[0][keys]):
            raise ValueError("Sample, one-step results or checkpoint pairs changed between runs")
        records.append(panel)
    if len(set(hashes)) != 3:
        raise ValueError("Expected three different forecast files")
    result = dict(paths_per_forecast=PLAN["paths"], forecasts_sha256=hashes)
    for group in ("scheduled", "timeout"):
        tables = []
        for panel in records:
            rows = panel.loc[panel.checkpoint.eq("timeout") == (group == "timeout")]
            tables.append(rows.groupby(["game_id", "engine"]).joint_crps.mean().unstack())
        result[group] = {}
        for name, base in (("team", "v3"), ("selected", "v3"), ("selected", "team")):
            diff = [(t[name] - t[base]).to_numpy() for t in tables]
            result[group][name + "_minus_" + base] = batch_comparison(diff)
    return result


def audit(inputs, warehouse, folder, repeats=None):
    lock = verify_lock(inputs)
    summary = json.loads((folder / "summary.json").read_text())
    season = summary["season"]
    expected = {"historical": PLAN["test_season"], "transfer": PLAN["transfer_season"]}
    hashes = panel_digest(inputs, range(season - PLAN["train_seasons"], season + 1))
    if (expected[summary["panel"]] != season or fingerprint(lock) != summary["selection_sha256"]
            or hashes != summary["inputs"]):
        raise ValueError("Panel or model differs from the recorded run")
    team, features = lock["team"], lock["features"]
    fold = Scores(inputs, warehouse, season, [team], features)
    if any(summary[k] != v for k, v in fold.info.items()):
        raise ValueError("Evaluation sample changed")
    result = dict(panel=summary["panel"], season=season, games=summary["games"], starts=summary["starts"],
                  selection_sha256=fingerprint(lock), checkpoints=check_paths(folder, summary, fold.games))
    if repeats:
        result["simulation_noise"] = simulation_noise([folder, *repeats])

    def measure(variant, names):
        scores = losses(fold.distribution(variant, names), fold.target)
        return pd.DataFrame(scores).groupby(fold.rows.game_id).mean()

    scores = {"v3": measure("frozen", []), "team": measure(team, []), "selected": measure(team, features)}
    saved = pd.read_csv(folder / "possession_scores.csv", dtype={"game_id": str}).set_index("game_id")
    result["brier"] = {}
    for outcome in ("joint", "points", "duration"):
        frame = pd.DataFrame({name: values[outcome] for name, values in scores.items()})
        if outcome == "joint":
            pd.testing.assert_frame_equal(frame, saved, check_exact=False, rtol=0, atol=1e-12)
        result["brier"][outcome] = paired_scores(frame)
    result["remove_one"] = {}
    for name in features:
        without = measure(team, [f for f in features if f != name])
        delta = scores["selected"] - without
        result["remove_one"][name] = {col: [float(d.mean()), *interval(d.to_numpy())]
                                      for col, d in delta.items()}
        np.testing.assert_allclose(result["remove_one"][name]["joint"], summary["brier"]["remove_one"][name],
                                   rtol=0, atol=1e-12)
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("inputs", "warehouse", "folder", "output"):
        parser.add_argument("--" + name, type=Path, required=True)
    parser.add_argument("--repeats", type=Path, nargs=2, help="Folders for batches 1 and 2, in order.")
    args = parser.parse_args()
    result = audit(args.inputs, args.warehouse, args.folder, args.repeats)
    with args.output.open("x", encoding="utf-8") as file:
        json.dump(result, file, indent=2, allow_nan=False)
        file.write("\n")
    print(result["panel"], result["checkpoints"])
    for name, scores in result["brier"].items():
        print(name, scores["differences"]["selected_minus_v3"])


if __name__ == "__main__":
    main()
