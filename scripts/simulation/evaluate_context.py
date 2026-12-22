"""Run the frozen context model and two reference samplers on unseen games."""
import argparse
from hashlib import sha256
import json
from pathlib import Path

import numpy as np
import pandas as pd

from scripts.simulation.context_data import CUTOFF, TEST_START, read_split, state_from_row
from scripts.simulation.context_knn import ContextIndex, ContextModel, outcome_codes
from scripts.simulation.context_references import references, analytic_scorer
from scripts.simulation.emr_simulation_engine import run_paths
from scripts.simulation.select_context import fingerprint, score_game


def crps(samples, actual):
    """Empirical CRPS = mean absolute error of draws minus half pairwise spread."""
    draws = np.sort(np.asarray(samples, dtype=float))
    n = len(draws)
    weights = 2 * np.arange(1, n + 1) - n - 1
    return float(np.abs(draws - actual).mean() - draws.dot(weights) / n ** 2)


def forecast_metrics(paths, home, away):
    margin = np.array([p["margin"] for p in paths])
    total = np.array([p["total"] for p in paths])
    win = float((margin > 0).mean())
    actual = int(home > away)
    clipped = np.clip(win, 1e-6, 1 - 1e-6)
    metrics = dict(win_prob=win, home_win=actual, brier=(win - actual) ** 2,
                   log_loss=float(-np.log(clipped if actual else 1 - clipped)))
    for label, values, truth in (("margin", margin, home - away), ("total", total, home + away)):
        low, high = np.quantile(values, [.1, .9], method="nearest")
        metrics.update({label + "_mean": values.mean(), label + "_actual": truth,
                        label + "_mae": abs(values.mean() - truth),
                        label + "_crps": crps(values, truth),
                        label + "_coverage80": float(low <= truth <= high),
                        label + "_width80": high - low})
    metrics["joint_crps"] = (metrics["margin_crps"] + metrics["total_crps"]) / 2
    return metrics


def model_from_lock(index, row, lock):
    spec = lock["selected"]
    return ContextModel(index, int(row.home_team_id), int(row.away_team_id),
                        spec["features"], spec["k"])


def evaluate_game(gid, rows, index, models, scorers, lock):
    protocol = lock["evaluation"]
    spec = lock["selected"]
    starts = rows.loc[rows.period_no.le(4) & rows.start_type.eq("period_start")]
    if list(starts.period_no) != [1, 2, 3, 4]:
        raise ValueError("Missing regulation start")
    model = model_from_lock(index, starts.iloc[0], lock)
    next_brier = score_game(index, rows, [(spec["k"], tuple(spec["features"]))])[0]
    positive = rows.loc[rows.start_seconds_remaining.gt(0)]
    targets = outcome_codes(positive.offense_points.to_numpy(), positive.duration_seconds.to_numpy())
    scores = {"context_knn_v2": next_brier}
    for name, predict in scorers.items():
        probs = np.stack([predict(row) for row in positive.itertuples()])
        scores[name] = (1 + np.square(probs).sum(axis=1)
                        - 2 * probs[np.arange(len(targets)), targets]).mean()
    for row in starts.itertuples():
        state = state_from_row(row)
        seed = f"{protocol['seed']}:{gid}:{row.period_no}"
        for name, engine in {**models, "context_knn_v2": model}.items():
            paths = run_paths(engine, state, {}, row.home_team_id, seed, range(protocol["paths"]))
            yield dict(game_id=gid, game_date=str(row.game_date.date()), period=row.period_no,
                       engine=name, next_brier=scores[name], paths=len(paths),
                       **forecast_metrics(paths, row.home_final, row.away_final))


METRICS = ["joint_crps", "margin_crps", "total_crps", "margin_mae", "total_mae",
           "brier", "log_loss", "margin_coverage80", "total_coverage80",
           "margin_width80", "total_width80", "next_brier"]


def summarize(results, protocol):
    engines = [*protocol["references"], "context_knn_v2"]
    if (results.duplicated(["game_id", "period", "engine"]).any()
            or not results.paths.eq(protocol["paths"]).all()
            or not results.groupby("game_id").size().eq(4 * len(engines)).all()
            or not np.isfinite(results[METRICS]).all().all()):
        raise ValueError("Incomplete or invalid forecast panel")
    games = results.groupby(["engine", "game_id"])[METRICS].mean()
    rng = np.random.default_rng(protocol["seed"])
    n = results.game_id.nunique()
    indices = rng.integers(n, size=(protocol["bootstrap_draws"], n))
    delta = {}
    for name in protocol["references"]:
        diff = games.loc["context_knn_v2"] - games.loc[name]
        delta[name] = {}
        for metric in METRICS:
            draws = diff[metric].to_numpy()[indices].mean(axis=1)
            delta[name][metric] = [float(diff[metric].mean()), *np.quantile(draws, [.025, .975]).tolist()]
    bands = pd.cut(results.win_prob, [0, .2, .4, .6, .8, 1.], include_lowest=True)
    calibration = results.groupby(["engine", bands], observed=True).agg(
        n=("home_win", "size"), forecast=("win_prob", "mean"), observed=("home_win", "mean"))
    calibration.index = calibration.index.map(lambda pair: str(pair[0]) + " " + str(pair[1]))
    return dict(means=games.groupby("engine").mean().T.to_dict(),
                paired_delta_and_95pct=delta, calibration=calibration.to_dict("index"),
                forecasts=len(results), paths=int(results.paths.sum()))


def validate_lock(lock, training):
    if (lock["version"] != "context_knn_v2" or lock["training_cutoff"] != CUTOFF
            or lock["test_start"] != TEST_START or fingerprint(training) != lock["training_sha256"]
            or lock["selected"] != lock["validation_grid"][0]):
        raise ValueError("Training snapshot or selection differs from lock")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--warehouse", required=True)
    parser.add_argument("--lock", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    lock = json.loads(args.lock.read_text(encoding="utf-8"))
    training, _ = read_split(args.warehouse, "train")
    validate_lock(lock, training)
    print("Training fingerprint and selection verified", flush=True)
    index = ContextIndex(training)
    models = references(training)
    scorers = {name: analytic_scorer(model) for name, model in models.items()}
    holdout, stats = read_split(args.warehouse, "holdout")
    if set(holdout.game_id).intersection(set(training.game_id) | set(lock["validation_game_ids"])):
        raise ValueError("Game crossed split boundary")
    output = args.output
    output.mkdir(parents=True, exist_ok=False)
    panel = output / "forecasts.csv"
    games = holdout.groupby("game_id")
    print("Eligible holdout games:", len(games), flush=True)
    for i, (gid, rows) in enumerate(games, 1):
        forecasts = pd.DataFrame(evaluate_game(gid, rows, index, models, scorers, lock))
        forecasts.to_csv(panel, index=False, mode="a", header=i == 1)
        if i == 1 or i % 10 == 0:
            print(f"{i}/{len(games)} games", flush=True)
    results = pd.read_csv(panel, dtype={"game_id": str})
    report = summarize(results, lock["evaluation"])
    report.update(holdout=stats, lock_sha256=sha256(args.lock.read_bytes()).hexdigest())
    (output / "summary.json").write_text(json.dumps(report, indent=2, allow_nan=False) + "\n",
                                         encoding="utf-8")
    print(report["means"])


if __name__ == "__main__":
    main()
