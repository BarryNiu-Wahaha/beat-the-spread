"""Evaluate the locked v4 forecast and v3 reference on two separate chronological panels."""
import argparse
from concurrent.futures import ProcessPoolExecutor
from functools import partial
from hashlib import sha256
import json
from pathlib import Path

import numpy as np
import pandas as pd

from scripts.simulation.evaluate_context import forecast_metrics, METRICS
from scripts.simulation.feature_model import FeatureModel, fit
from scripts.simulation.roster_checkpoints import checkpoints
from scripts.simulation.roster_history import LOCK, PLAN, fingerprint, training_rows
from scripts.simulation.roster_model import RosterModel, SELECTED
from scripts.simulation.select_roster_features import Scores, interval, panel_digest

ARMS = ("v3", "team", "selected")
_POOL = None


def verify_lock(inputs):
    lock = json.loads(LOCK.read_text(encoding="utf-8"))
    hashes = panel_digest(inputs, [int(s) for s in lock["validation_inputs"]])
    if (lock["version"] != PLAN["version"] or lock["protocol_sha256"] != fingerprint(PLAN)
            or lock["team"] != "update" or lock["features"] != SELECTED
            or hashes != lock["validation_inputs"]):
        raise ValueError("Selection, protocol or development data changed")
    return lock


def paired_scores(frame):
    result = dict(means=frame.mean().to_dict(), differences={})
    for name, reference in [("team", "v3"), ("selected", "v3"), ("selected", "team")]:
        delta = (frame[name] - frame[reference]).to_numpy()
        result["differences"][name + "_minus_" + reference] = [float(delta.mean()), *interval(delta)]
    return result


def possession_summary(fold, output, team, features):
    rows = fold.rows
    raw = pd.DataFrame(dict(v3=fold.one_step("frozen", []), team=fold.one_step(team, []),
                            selected=fold.one_step(team, features)))
    by_game = raw.groupby(rows.game_id).mean()
    by_game.to_csv(output / "possession_scores.csv")
    result = paired_scores(by_game)
    result["remove_one"] = {}
    for name in features:
        other = [n for n in features if n != name]
        diff = raw.selected - fold.one_step(team, other)
        changes = diff.groupby(rows.game_id).mean().to_numpy()
        result["remove_one"][name] = [float(changes.mean()), *interval(changes)]
    masks = dict(early=rows.games_before.lt(10), later=rows.games_before.ge(10),
                 continuity_low=rows.continuity.lt(.6), continuity_high=rows.continuity.ge(.6),
                 continuity_unknown=rows.continuity.isna(), leader_known=rows.leader_on.notna(),
                 leader_unknown=rows.leader_on.isna(), after_timeout=rows.after_timeout.eq(1),
                 end_clock=rows.start_seconds_remaining.le(45))
    result["slices"] = {}
    for label, mask in masks.items():
        group = raw.loc[mask].groupby(rows.loc[mask, "game_id"]).mean()
        if len(group):
            result["slices"][label] = dict(games=len(group), starts=int(mask.sum()), **paired_scores(group))
    return result


def init_worker(inputs, season, effects):
    global _POOL
    _POOL = (*fit(training_rows(inputs, season)), effects)


def forecast(task, *, batch=0):
    gid, starts, adjustments, final_home, final_away = task
    index, rules, effects = _POOL
    first = starts[0][2]
    home, away = first["home_team_id"], first["away_team_id"]
    models = {"v3": FeatureModel(index, home, away, rules),
              "team": RosterModel(index, home, away, rules, adjustments, {}),
              "selected": RosterModel(index, home, away, rules, adjustments, effects)}
    records = []
    # Batch zero is the registered run. Other batches change only the random
    # path IDs, keeping the same IDs across models at a given checkpoint.
    path_ids = range(batch * PLAN["paths"], (batch + 1) * PLAN["paths"])
    for label, seq, state in starts:
        seed = f"{PLAN['seed']}:{gid}:{seq}"
        for name, model in models.items():
            paths = model.simulate(state, {}, home, seed, path_ids)
            metrics = forecast_metrics(paths, final_home, final_away)
            records.append(dict(game_id=gid, checkpoint=label, seq=seq, engine=name,
                                paths=len(paths), **metrics))
    return records


def path_summary(panel):
    keys = ["game_id", "checkpoint"]
    if (panel.duplicated(keys + ["engine"]).any() or set(panel.engine) != set(ARMS)
            or not panel.groupby(keys).size().eq(len(ARMS)).all()
            or not panel.groupby(keys).seq.nunique().eq(1).all()
            or not panel.paths.eq(PLAN["paths"]).all()):
        raise ValueError("Unpaired checkpoint forecasts")
    groups = {"scheduled": panel.loc[panel.checkpoint.ne("timeout")],
              "timeout": panel.loc[panel.checkpoint.eq("timeout")]}
    result = {}
    for label, group in groups.items():
        if not len(group):
            continue
        result[label] = dict(games=group.game_id.nunique(), forecasts=len(group),
                             paths=int(group.paths.sum()))
        for metric in METRICS:
            if metric == "next_brier":
                continue
            frame = group.groupby(["game_id", "engine"])[metric].mean().unstack()
            if not np.isfinite(frame.to_numpy()).all():
                raise ValueError("Non-finite score")
            result[label][metric] = paired_scores(frame)
    return result


def evaluate(inputs, warehouse, events, output, panel, workers, batch=0):
    lock = verify_lock(inputs)
    team, features = lock["team"], lock["features"]
    season = PLAN["test_season"] if panel == "historical" else PLAN["transfer_season"]
    output.mkdir(parents=True, exist_ok=False)
    fold = Scores(inputs, warehouse, season, [team], features)
    summary = dict(panel=panel, season=season, selection_sha256=fingerprint(lock), **fold.info)
    if batch:
        summary["supplemental_batch"] = batch
    summary["brier"] = possession_summary(fold, output, team, features)
    tasks, summary["skipped"] = checkpoints(fold, events, team)
    summary["inputs"] = panel_digest(inputs, range(season-PLAN["train_seasons"], season+1))
    (output / "one_step.json").write_text(json.dumps(summary, indent=2, allow_nan=False) + "\n")
    print("Scored", fold.info, summary["brier"]["differences"], "skips", summary["skipped"], flush=True)
    effects = fold.effects
    del fold
    destination = output / "forecasts.csv"
    with ProcessPoolExecutor(max_workers=workers, initializer=init_worker,
                             initargs=(inputs, season, effects)) as pool:
        for i, rows in enumerate(pool.map(partial(forecast, batch=batch), tasks), 1):
            pd.DataFrame(rows).to_csv(destination, index=False, mode="a", header=i == 1)
            if i % 10 == 0 or i == 1:
                print(f"Completed {i}/{len(tasks)} games", flush=True)
    records = pd.read_csv(destination, dtype={"game_id": str})
    if set(records.game_id) != {task[0] for task in tasks}:
        raise ValueError("Forecast games changed")
    summary["path_results"] = path_summary(records)
    summary["forecasts_sha256"] = sha256(destination.read_bytes()).hexdigest()
    (output / "summary.json").write_text(json.dumps(summary, indent=2, allow_nan=False) + "\n")
    print("Scheduled CRPS", summary["path_results"]["scheduled"]["joint_crps"], flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("inputs", "warehouse", "events", "output"):
        parser.add_argument("--" + name, type=Path, required=True)
    parser.add_argument("--panel", choices=("historical", "transfer"), required=True)
    parser.add_argument("--workers", type=int, default=4)
    parser.add_argument("--batch", type=int, choices=(0, 1, 2), default=0,
                        help="Use 0 for the locked run and 1 or 2 for a simulation noise check.")
    evaluate(**vars(parser.parse_args()))
