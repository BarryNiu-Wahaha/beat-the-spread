"""Describe the frozen v3 sample pool and same-team shot history before its cutoff."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
import sqlite3

import pandas as pd

from scripts.simulation.feature_history import SPEC


def pool_age(model):
    """Sum stored base weights before neighborhood and matchup adjustments."""
    meta = json.loads((model / "features.json").read_text(encoding="utf-8"))
    manifest = json.loads((model / "manifest.json").read_text(encoding="utf-8"))
    pool = model / "pool.parquet"
    if (meta["version"] != SPEC["version"] or meta["training_cutoff"] != SPEC["deployment_cutoff"]
            or sha256(pool.read_bytes()).hexdigest() != manifest["pool_sha256"]
            or sha256((model / "manifest.json").read_bytes()).hexdigest() != meta["manifest_sha256"]):
        raise ValueError("Expected the frozen v3 replay pool")
    mass = pd.read_parquet(pool, columns=["mass"]).mass
    if len(mass) != manifest["rows"] or not mass.isin([1., .5, .25, .02]).all():
        raise ValueError("Unexpected row count or age weights")
    return [dict(weight=float(weight), rows=int(count), share=float(weight * count / mass.sum()))
            for weight, count in mass.value_counts().sort_index(ascending=False).items()]


def attempts(database):
    """Reconcile both teams' player-attributed attempts to regular-season game totals."""
    seasons = SPEC["deployment_pool"]
    where = ("season_type = 'Regular Season' AND CAST(season_id AS INTEGER) BETWEEN ? AND ? "
             "AND game_date < ?")
    params = (min(seasons), max(seasons), SPEC["deployment_cutoff"])
    with sqlite3.connect(database.resolve().as_uri() + "?mode=ro", uri=True) as db:
        db.execute("PRAGMA query_only=ON")
        games = pd.read_sql_query(
            "SELECT game_id, season_id, team_id_home, team_id_away, fga_home, fga_away "
            "FROM game WHERE " + where, db, params=params)
        shots = pd.read_sql_query(
            "SELECT DISTINCT game_id, period, eventnum, eventmsgtype, "
            "CAST(player1_team_id AS INTEGER) AS team, CAST(player1_id AS INTEGER) AS shooter "
            "FROM play_by_play WHERE eventmsgtype IN (1, 2) AND game_id IN "
            "(SELECT game_id FROM game WHERE " + where + ")", db, params=params)
    if games.game_id.duplicated().any() or set(games.season_id.astype(int)) != set(seasons):
        raise ValueError("Unexpected history window or duplicate schedule")
    boxes = pd.concat([pd.DataFrame(dict(game=games.game_id, season=games.season_id.astype(int),
                                         team=games["team_id_" + side].astype(int),
                                         expected=games["fga_" + side]))
                       for side in ("home", "away")], ignore_index=True)
    shots = shots.rename(columns={"game_id": "game"})
    shots = shots.merge(boxes[["game", "team", "season"]], how="left", on=["game", "team"],
                        validate="many_to_one")
    invalid = (shots.duplicated(["game", "period", "eventnum"], keep=False)
               | shots.season.isna() | ~shots.shooter.gt(0))
    bad = set(shots.loc[invalid, "game"])
    counts = shots.groupby(["game", "team"]).size().rename("observed")
    checks = boxes.join(counts, on=["game", "team"])
    bad.update(checks.loc[checks.observed.ne(checks.expected), "game"])
    clean = shots.loc[~shots.game.isin(bad)]
    identified = shots.loc[shots.season.notna() & shots.shooter.gt(0)]
    coverage = [dict(season=int(s), scheduled=len(g), excluded=int(g.game_id.isin(bad).sum()))
                for s, g in games.groupby("season_id")]
    if clean.empty or len(clean) != boxes.loc[~boxes.game.isin(bad), "expected"].sum():
        raise ValueError("Shot attribution does not reconcile to the retained schedule")
    return clean, identified, coverage


def shot_history(shots, identified):
    """Compare the same current shots against strict and more inclusive prior records."""
    *previous, current = SPEC["deployment_pool"]
    now = shots.loc[shots.season.eq(current), ["team", "shooter"]]
    groups = {"league": now, "Dallas": now.loc[now.team.eq(1610612742)],
              "San Antonio": now.loc[now.team.eq(1610612759)]}
    result = {}
    for season in previous:
        prior = shots.loc[shots.season.eq(season), ["team", "shooter"]].drop_duplicates()
        if set(prior.team) != set(now.team) or len(set(now.team)) != 30:
            raise ValueError("Incomplete team coverage")
        old = pd.MultiIndex.from_frame(prior)
        any_record = pd.MultiIndex.from_frame(
            identified.loc[identified.season.eq(season), ["team", "shooter"]].drop_duplicates())
        result[season] = {}
        for name, group in groups.items():
            pairs = pd.MultiIndex.from_frame(group)
            absent = ~pairs.isin(old)
            # A missing prior attempt could reflect an excluded game. Relax only the prior lookup.
            relaxed = ~pairs.isin(any_record)
            result[season][name] = dict(attempts=len(group), without_prior_attempt=int(absent.sum()),
                                        share=float(absent.mean()), relaxed_prior_share=float(relaxed.mean()))
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--database", type=Path, default=Path("data/raw/nba.sqlite"))
    parser.add_argument("--model", type=Path, required=True)
    parser.add_argument("--output", type=Path, help="Optional new file for the aggregate report")
    args = parser.parse_args()
    weights = pool_age(args.model)
    shots, identified, coverage = attempts(args.database)
    result = dict(cutoff_exclusive=SPEC["deployment_cutoff"], pool=weights, schedule=coverage,
                  current_season=SPEC["deployment_pool"][-1], comparisons=shot_history(shots, identified))
    report = json.dumps(result, indent=2, allow_nan=False)
    if args.output:
        with args.output.open("x", encoding="utf-8") as dest:
            print(report, file=dest)
    print(report)


if __name__ == "__main__":
    main()
