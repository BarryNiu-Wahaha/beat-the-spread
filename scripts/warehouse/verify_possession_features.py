"""Check downloaded EMR data against local source tables, without fitting or scoring a model."""
import argparse
from collections import defaultdict
from itertools import groupby
import json
from pathlib import Path

import pandas as pd
import pyarrow.dataset as ds

from scripts.warehouse.possession_features import FORM, possession_states, team_history, team_rows


def keyed(frame):
    rows = frame.sort_values("game_id").itertuples(index=False)
    return {key: list(group) for key, group in groupby(rows, key=lambda r: r.game_id)}


def read(path, where=None, columns=None):
    data = ds.dataset(str(path), format="parquet", partitioning="hive")
    return data.to_table(columns=columns, filter=where).to_pandas()


def verify_form(directory):
    totals = pd.read_parquet(directory / "team_totals.parquet")
    games = defaultdict(list)
    for row in totals.to_dict("records"):
        for team, game in team_rows(row):
            games[team].append(game)
    names = ["game_id", "season_id", "team_id", "game_date", "prior_date", "prior_games",
             "rest_days", "back_to_back", *FORM]
    expected = pd.DataFrame([row for item in games.items() for row in team_history(item)], columns=names)
    actual = read(directory / "team_form")
    def ordered(frame):
        return frame[names].sort_values(["game_id", "team_id"]).reset_index(drop=True)
    pd.testing.assert_frame_equal(ordered(actual), ordered(expected), check_dtype=False,
                                  check_exact=False, rtol=1e-12, atol=1e-12)
    if not actual.loc[actual.prior_games.gt(0), "prior_date"].lt(
            actual.loc[actual.prior_games.gt(0), "game_date"]).all():
        raise ValueError("Lookahead in form table")
    return dict(rows=len(actual), season_openers=int(actual.prior_games.eq(0).sum()),
                missing_per_feature={name: int(actual[name].isna().sum()) for name in FORM})


def verify_history(directory, warehouse, events):
    manifest = json.loads(next((directory / "verified").glob("part-*")).read_text(encoding="utf-8"))
    audit = read(warehouse / "game_audit", columns=["game_id", "status", "possessions"])
    games = read(warehouse / "dim_game", columns=["game_id", "season_id", "game_date",
                                                 "home_team_id", "away_team_id"]).merge(
        audit, on="game_id", validate="one_to_one")
    dates = pd.to_datetime(games.game_date)
    eligible = games.loc[games.status.eq("accepted") & ((dates.ge("2013-10-01") & dates.lt("2023-03-01"))
                                                        | games.game_id.eq("0022201224"))]
    result = {"team_form": verify_form(directory), "seasons": []}
    names = ["game_id", "season_id", "period_no", "start_event", "seq", "team_fouls", "late_fouls",
             "offense_fouls", "offense_late", "bonus", "after_timeout", "recent_seconds",
             "start_credit", "end_credit", "defense_offsets", "offense_offsets", "timeout_during"]
    for season, group in eligible.groupby("season_id"):
        season = int(season)
        in_games = ds.field("game_id").isin(group.game_id)
        where = ds.field("season_id") == season
        facts = keyed(read(warehouse / "fact_possession", where & in_games))
        actions = keyed(read(events, (ds.field("source_season") == season) & in_games
                             & ds.field("eventmsgtype").isin([5, 6, 9])))
        saved = read(directory / "possession_context", where)
        if set(saved.game_id) != set(group.game_id) or saved.duplicated(["game_id", "period_no", "start_event"]).any():
            raise ValueError("Unexpected membership or duplicate start")
        for name in ("recent_seconds", "defense_offsets", "offense_offsets"):
            saved[name] = saved[name].map(list)
        ordered = saved[names].sort_values(["game_id", "seq"]).itertuples(index=False, name=None)
        for game in group.sort_values("game_id").itertuples(index=False):
            expected = possession_states(game, facts[game.game_id], actions.get(game.game_id, []))
            for row in expected:
                if row != next(ordered):
                    raise ValueError(f"Readback mismatch at {row[:5]}")
        if next(ordered, None) is not None:
            raise ValueError("Unexpected saved possession")
        result["seasons"].append(dict(season_id=season, games=len(group), starts=len(saved),
                                      bonus=int(saved.bonus.sum()), timeout=int(saved.after_timeout.sum()),
                                      steals=int(saved.start_credit.sum())))
        print("Verified", season, len(saved), flush=True)
    if (len(eligible) != manifest["accepted_games"] or sum(s["starts"] for s in result["seasons"]) != manifest["possessions"]
            or result["team_form"]["rows"] != manifest["team_games"] or result["seasons"] != manifest["seasons"]):
        raise ValueError("EMR totals and local readback differ")
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("warehouse", "events", "directory"):
        parser.add_argument("--" + name, required=True, type=Path)
    args = parser.parse_args()
    report = verify_history(args.directory, args.warehouse, args.events)
    (args.directory / "readback.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    print("All team and possession features match")


if __name__ == "__main__":
    main()
