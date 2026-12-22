"""Generate paired final-score draws from the v4 team-only engine, one fold at a time."""
import argparse
from concurrent.futures import ProcessPoolExecutor
from hashlib import sha256
import json
from pathlib import Path

import numpy as np
import pandas as pd
import pyarrow.dataset as ds

from scripts.simulation.context_data import complete_replays
from scripts.simulation.feature_model import fit, with_observation
from scripts.simulation.roster_checkpoints import query_state, technical_clocks
from scripts.simulation.roster_history import eligible, fingerprint, team_adjustments
from scripts.simulation.roster_model import RosterModel
from scripts.warehouse.prepare_calibration import LOCK, PLAN, digest
from scripts.warehouse.verify_possession_features import read

_POOL = None


def load_season(directory, season):
    manifest = json.loads((directory / "inputs.json").read_text(encoding="utf-8"))
    record, = [r for r in manifest if r["season"] == season]
    file = directory / f"{season}.parquet"
    if digest(file) != record["sha256"]:
        raise ValueError("Prepared input changed")
    rows = pd.read_parquet(file)
    if (len(rows) != record["starts"] or rows.game_id.nunique() != record["games"]
            or not rows.season_id.eq(season).all() or {"home_final", "away_final"} & set(rows.columns)
            or rows.game_date.max() >= pd.Timestamp(PLAN["blind_from"])):
        raise ValueError("Invalid regular season panel")
    return rows


def history(dev, season):
    if season not in (PLAN["fit"], PLAN["validation"], PLAN["test"]):
        raise ValueError("Unregistered season")
    prior = [load_season(dev, s) for s in range(season - 3, season)]
    data = eligible(pd.concat(prior, ignore_index=True)).sort_values(["game_id", "seq"]).reset_index(drop=True)
    cutoff = pd.Timestamp(year=season - 20000, month=10, day=1)
    days = (cutoff - data.game_date).dt.days
    if days.min() <= 0:
        raise ValueError("Reference history must precede the season")
    data["mass"] = np.select([days < 365.25, days < 730.5, days < 1095.75],
                             [1., .5, .25], default=.02)
    return data


def locked_map(dev):
    lock = json.loads(LOCK.read_text(encoding="utf-8"))
    if (fingerprint(PLAN) != lock["protocol"] or lock["method"] not in PLAN["candidates"]
            or lock["development"] != digest(dev / "inputs.json")
            or fingerprint(lock["mapping"]) != lock["mapping_sha256"]):
        raise ValueError("Calibration plan, inputs or map changed")
    return lock


def pace_proxy(prefix, home):
    """A deterministic comparison for C and D. Only observed first-half outcomes enter."""
    if not prefix.period_no.le(2).all():
        raise ValueError("Expected a first-half prefix")
    durations = prefix.loc[prefix.offense_team_id.eq(home), "duration_seconds"].tail(20).to_numpy()
    if len(durations) != 20:
        return 1.
    shift = durations[10:].mean() - durations[:10].mean()
    return 1.2 if shift <= -2 else 1 / 1.2 if shift >= 2 else 1.


def tasks_for_season(dev, panel, season, warehouse, events):
    training = history(dev, season)
    rows = load_season(panel, season)
    if (training.game_date.max() >= rows.game_date.min()
            or set(rows.game_id).intersection(training.game_id)):
        raise ValueError("Training and evaluation overlap")
    ids = rows.game_id.unique()
    where = (ds.field("season_id") == season) & ds.field("game_id").isin(ids)
    scores = read(warehouse / "dim_game", where, ["game_id", "home_final", "away_final"])
    tech = read(warehouse / "fact_technical_ft", where)
    games = complete_replays(rows.merge(scores, on="game_id", validate="many_to_one"), tech)
    if len(games) != len(rows):
        raise ValueError("Official score or game clock mismatch")
    index, _ = fit(training)
    updates = team_adjustments(training, games, index, {}, ["update"])["update"]
    clocks = technical_clocks(events, season, tech, ids)
    tasks, actual = [], {}
    for gid, game in games.sort_values(["game_date", "seq"]).groupby("game_id", sort=False):
        first = game.iloc[0]
        home, away = int(first.home_team_id), int(first.away_team_id)
        factors = {t: updates[gid, t] for t in (home, away)}
        actual[gid] = (int(first.home_final - first.away_final), int(first.home_final + first.away_final))
        p, clock = game.period_no, game.start_seconds_remaining
        opening = game.start_type.eq("period_start")
        queries = (p.eq(1) & opening, p.eq(2) & clock.le(360),
                   p.eq(3) & opening, p.eq(4) & clock.le(180))
        starts = []
        for label, mask in zip(PLAN["checkpoints"], queries, strict=True):
            query = game.loc[mask & clock.gt(0)]
            if query.empty:
                raise ValueError(f"Missing checkpoint {gid} {label}")
            row = next(query.itertuples(index=False))
            state = query_state(row, game, clocks[gid, row.period_no])
            if state is None:
                raise ValueError(f"Score mismatch at {gid} {label}")
            observed = dict(after_timeout=row.after_timeout, start_credit=row.start_credit)
            starts.append((label, int(row.seq), with_observation(state, observed)))
        proxy = pace_proxy(game.loc[p.le(2)], home) if season == PLAN["test"] else None
        tasks.append((gid, factors, starts, proxy))
    return tasks, actual


def initialize(dev, season):
    global _POOL
    _POOL = fit(history(dev, season))


def simulate(index, rules, gid, factors, seq, state, team, weights):
    model = RosterModel(index, state["home_team_id"], state["away_team_id"], rules, factors, {})
    seed = f"calibration-v5:{PLAN['seed']}:{gid}:{seq}"
    paths = model.simulate(state, weights, team, seed, range(PLAN["paths"]), PLAN["horizon"])
    paired = np.array([(p["margin"], p["total"]) for p in paths], dtype=np.int16)
    if (len(paired) != PLAN["paths"] or (paired[:, 0] == 0).any()
            or ((paired[:, 1] - paired[:, 0]) % 2).any()):
        raise ValueError("Inconsistent final-score paths")
    return paired


def forecast_game(task):
    gid, factors, starts, proxy = task
    results = []
    for label, seq, state in starts:
        home = state["home_team_id"]
        baseline = simulate(*_POOL, gid, factors, seq, state, home, {})
        results.append((gid, label, seq, "A", 1., baseline))
        if proxy is not None and label == "q3_open":
            scenario = baseline if proxy == 1. else simulate(*_POOL, gid, factors, seq, state, home, {"pace": proxy})
            results.append((gid, label, seq, "C", proxy, scenario))
    return results


def generate(dev, panel, stage, warehouse, events, output, workers):
    season = PLAN[stage]
    if stage == "test":
        locked_map(dev)
    if stage != "test" and panel != dev:
        raise ValueError("Expected development inputs")
    if output.exists():
        raise FileExistsError(output)
    tasks, truth = tasks_for_season(dev, panel, season, warehouse, events)
    print(stage, len(tasks), "games confirmed", flush=True)
    records = []
    with ProcessPoolExecutor(workers, initializer=initialize, initargs=(dev, season)) as pool:
        for i, predictions in enumerate(pool.map(forecast_game, tasks), 1):
            records.extend(predictions)
            if i == 1 or i % 25 == 0:
                print(stage, i, "/", len(tasks), flush=True)
    columns = ["game_id", "checkpoint", "seq", "arm", "pace", "paths"]
    data = dict(zip(columns, zip(*records, strict=True), strict=True))
    data["actual"] = np.array([truth[g] for g in data["game_id"]], dtype=np.int16)
    data["season"] = season
    data["protocol"] = fingerprint(PLAN)
    data["inputs"] = digest(panel / "inputs.json")
    data["dev"] = digest(dev / "inputs.json")
    with output.open("xb") as file:
        np.savez_compressed(file, **data)
    print(stage, len(records), "forecasts including any exact passes", digest(output), flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("dev", "panel", "warehouse", "events", "output"):
        parser.add_argument("--" + name, type=Path, required=True)
    parser.add_argument("--stage", choices=("fit", "validation", "test"), required=True)
    parser.add_argument("--workers", type=int, default=6)
    generate(**vars(parser.parse_args()))
