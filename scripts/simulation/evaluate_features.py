"""Evaluate the frozen choice once on an earlier, separate historical season."""
import argparse
from concurrent.futures import ProcessPoolExecutor
from hashlib import sha256
import json
from pathlib import Path

import numpy as np
import pandas as pd

from scripts.simulation.context_data import state_from_row
from scripts.simulation.context_knn import ContextIndex, ContextModel
from scripts.simulation.emr_simulation_engine import run_paths
from scripts.simulation.endgame_context import EndgameModel
from scripts.simulation.evaluate_context import forecast_metrics, METRICS
from scripts.simulation.feature_history import SPEC, read_history
from scripts.simulation.feature_model import FeatureModel, fit, selection, with_observation
from scripts.simulation.select_features import FoldScores, fold_frames, paired
from scripts.warehouse.verify_possession_features import read

ARMS = ("context", "steal_endgame", "selected")
# Each Windows worker owns its indices. Never share a mutable sampler between games.
_POOL = None


def initialize(warehouse, features):
    global _POOL
    season = SPEC["test"]
    prior = list(range(season - SPEC["train_seasons"], season))
    train = read_history(warehouse, features, prior, cutoff=f"{season - 20000}-10-01")
    _POOL = (ContextIndex(train), *fit(train))


def forecasts(game):
    gid, starts = game
    original, enriched, rules = _POOL
    first = starts[0][0]
    home, away = first["home_team_id"], first["away_team_id"]
    plain = ContextModel(original, home, away, SPEC["features"], SPEC["k"])
    split = EndgameModel(enriched, home, away, SPEC["features"], SPEC["k"], rules["ft"])
    final = FeatureModel(enriched, home, away, rules)
    records = []
    for state, observed in starts:
        current = with_observation(state, observed)
        seed = f"{SPEC['seed']}:{gid}:{state['period']}"
        ids = range(SPEC["paths"])
        for name, model in zip(ARMS, [plain, split, final], strict=True):
            if name == "selected":
                paths = final.simulate(current, {}, home, seed, ids)
            else:
                paths = run_paths(model, state if name == "context" else current, {}, home, seed, ids)
            records.append(dict(game_id=gid, period=state["period"], engine=name, paths=len(paths),
                                **forecast_metrics(paths, observed["home_final"], observed["away_final"])))
    return records


def checkpoints(evaluation):
    rank = lambda gid: sha256(("feature-v3:" + gid).encode()).hexdigest()
    chosen = sorted(evaluation.game_id.unique(), key=rank)[:SPEC["path_games"]]
    if len(chosen) != SPEC["path_games"]:
        raise ValueError("Insufficient test games")
    inputs = []
    for gid in chosen:
        opens = evaluation.loc[evaluation.game_id.eq(gid) & evaluation.start_type.eq("period_start")
                               & evaluation.period_no.le(4)]
        if opens.period_no.tolist() != [1, 2, 3, 4]:
            raise ValueError("Missing checkpoint")
        starts = [(state_from_row(r), dict(start_credit=0, after_timeout=0,
                                           home_final=int(r.home_final), away_final=int(r.away_final)))
                  for r in opens.itertuples()]
        inputs.append((gid, starts))
    return inputs


def paired_comparisons(by_game):
    results = {}
    for ref in ARMS[:-1]:
        delta = by_game["selected"] - by_game[ref]
        results[ref] = [float(delta.mean()), *paired(delta.to_numpy())]
    return results


def aggregate(panel):
    if (len(panel) != SPEC["path_games"] * 4 * len(ARMS)
            or panel.game_id.nunique() != SPEC["path_games"]
            or panel.duplicated(["game_id", "period", "engine"]).any()
            or not panel.paths.eq(SPEC["paths"]).all() or set(panel.engine) != set(ARMS)
            or set(panel.period) != {1, 2, 3, 4}):
        raise ValueError("Invalid forecast membership")
    result = {}
    for metric in (name for name in METRICS if name != "next_brier"):
        by_game = panel.groupby(["game_id", "engine"])[metric].mean().unstack()
        if not np.isfinite(by_game.to_numpy()).all():
            raise ValueError(f"Incomplete {metric}")
        result[metric] = {"means": by_game.mean().to_dict(), "paired": paired_comparisons(by_game)}
    return result

def main():
    import pyarrow.dataset as ds
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("warehouse", "features", "output"):
        parser.add_argument("--" + name, required=True, type=Path)
    parser.add_argument("--workers", type=int, default=2)
    args = parser.parse_args()
    lock = selection(args.features)
    args.output.mkdir(parents=True, exist_ok=False)
    season = SPEC["test"]
    training, evaluation = fold_frames(args.warehouse, args.features, season)
    forms = read(args.features / "team_form", ds.field("season_id") <= season)
    fold = FoldScores(training, evaluation, forms)
    for name in lock["selected"]:
        fold.add(name)
    by_game = pd.DataFrame(dict(context=fold.original, steal_endgame=fold.base, selected=fold.score()),
                           index=fold.games)
    by_game.to_csv(args.output / "possession_scores.csv", index_label="game_id")
    result = dict(season=season, train_rows=len(training), train_games=training.game_id.nunique(),
                  train_last=str(training.game_date.max().date()),
                  first=str(evaluation.game_date.min().date()), last=str(evaluation.game_date.max().date()),
                  starts=len(fold.rows), games=len(by_game), selected=lock["selected"],
                  brier=by_game.mean().to_dict(), paired_brier=paired_comparisons(by_game))
    print("One-step evaluation complete", result, flush=True)
    tasks = checkpoints(evaluation)
    del fold, training, evaluation, forms
    file = args.output / "forecasts.csv"
    with ProcessPoolExecutor(max_workers=args.workers, initializer=initialize,
                             initargs=(args.warehouse, args.features)) as pool:
        for i, rows in enumerate(pool.map(forecasts, tasks), 1):
            pd.DataFrame(rows).to_csv(file, index=False, header=i == 1, mode="a")
            if i == 1 or i % 10 == 0:
                print(f"{i}/{len(tasks)} test games scored", flush=True)
    panel = pd.read_csv(file, dtype={"game_id": str})
    if set(panel.game_id) != {gid for gid, _ in tasks}:
        raise ValueError("Unexpected games in forecast panel")
    result.update(forecasts=len(panel), paths=int(panel.paths.sum()), path_games=len(tasks),
                  checkpoint_metrics=aggregate(panel),
                  panel_sha256=sha256(file.read_bytes()).hexdigest())
    (args.output / "summary.json").write_text(json.dumps(result, indent=2, allow_nan=False) + "\n",
                                              encoding="utf-8")
    print("Forecasts", len(panel), result["checkpoint_metrics"]["joint_crps"])


if __name__ == "__main__":
    main()
