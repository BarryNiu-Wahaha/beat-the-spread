"""Chronological possession snapshots for the offline KNN study (local Parquet or S3)."""
import json
from pathlib import Path

import numpy as np
import pandas as pd
import pyarrow.dataset as ds

PRIOR = Path(__file__).resolve().parents[2] / "data/metadata/standardized_knn_holdout_protocol.json"
TRAIN_START = "2019-10-01"
CUTOFF = "2023-01-01"
TEST_START = "2023-03-01"
STOP = "2023-04-10"
OUTCOMES = ["offense_points", "duration_seconds", "fg2_attempts", "fg3_attempts",
            "offensive_ft_attempts", "turnovers", "end_type"]
KEY = ["game_id", "period_no", "start_event"]


def split_games(games, split):
    """Use the same frozen history in both evaluation windows."""
    windows = {"train": (TRAIN_START, CUTOFF), "validation": (CUTOFF, TEST_START),
               "holdout": (TEST_START, STOP)}
    start, stop = windows[split]
    prior = json.loads(PRIOR.read_text(encoding="utf-8"))
    seen = set(prior["validation_games"]) | {prior["test_game"]["game_id"]}
    dates = games.game_date
    return games.loc[(dates >= start) & (dates < stop) & ~games.game_id.isin(seen)].copy()


def read_split(root, split):
    def read(name, columns=None, where=None):
        table = ds.dataset(f"{str(root).rstrip('/')}/{name}", format="parquet", partitioning="hive")
        return table.to_table(columns=columns, filter=where).to_pandas()

    training = split == "train"
    # Keep result columns out of the training frame entirely.
    cols = ["game_id", "season_id", "game_date", "home_team_id", "away_team_id"]
    if not training:
        cols += ["home_final", "away_final"]
    games = read("dim_game", cols)
    games["game_date"] = pd.to_datetime(games.game_date)
    games = split_games(games, split)
    audits = read("game_audit", ["game_id", "season_id", "status", "possessions"])
    games = games.merge(audits, on=["game_id", "season_id"], validate="one_to_one")
    stats = {"game_status": {str(k): int(v) for k, v in games.status.value_counts().items()}}
    eligible = ["accepted", "partial"] if training else ["accepted"]
    games = games.loc[games.status.isin(eligible)]
    if games.empty:
        raise ValueError(f"No eligible games in {split}")
    where = ds.field("season_id").isin(games.season_id.unique().tolist())
    where &= ds.field("game_id").isin(games.game_id.tolist())
    facts = read("fact_possession", where=where)
    data = facts.merge(games, on=["game_id", "season_id"], validate="many_to_one")
    actual = data.groupby("game_id").size().reindex(games.game_id, fill_value=0)
    if len(data) != len(facts) or not np.array_equal(actual.to_numpy(), games.possessions.to_numpy()):
        raise ValueError("Warehouse readback differs from game audit")
    stats.update(input_rows=len(data), null_fields=int(data.isna().sum().sum()),
                 duplicate_starts=int(data.duplicated(KEY).sum()))
    if stats["null_fields"]:
        raise ValueError("Missing fields in possession snapshot")
    home = data.offense_team_id == data.home_team_id
    data["defense_team_id"] = np.where(home, data.away_team_id, data.home_team_id)
    clock = data.start_seconds_remaining
    valid = ((data.period_no >= 1)
             & (clock >= 0) & (clock <= np.where(data.period_no <= 4, 720, 300))
             & (data.duration_seconds >= 0) & (data.duration_seconds <= clock)
             & (data.offense_points >= 0) & (home | (data.offense_team_id == data.away_team_id))
             & (home == data.is_home_offense))
    reversed_ids = data.end_event < data.start_event
    stats["reversed_event_ids"] = int(reversed_ids.sum())
    if training:
        valid &= ~reversed_ids
    stats["invalid_rows"] = int((~valid).sum())
    if training:
        # Same pool eligibility for the conditional, standardized KNN and challenger engines.
        stats["period_end_rows"] = int((valid & data.end_type.eq("period_end")).sum())
        data = data.loc[valid & data.end_type.ne("period_end")].copy()
        days = (pd.Timestamp(CUTOFF) - data.game_date).dt.days
        data["mass"] = np.select([days < 365.25, days < 730.5, days < 1095.75],
                                 [1.0, .5, .25], default=.02)
    else:
        invalid = ~valid | data.duplicated(KEY, keep=False)
        data = data.loc[~data.game_id.isin(data.loc[invalid, "game_id"])].copy()
        # Event IDs can be out of order. Only use regulation quarter boundaries
        # for final-score forecasts, and warehouse start margins for one-step scores.
        technical = read("fact_technical_ft", where=where)
        stats["technical_points"] = int(technical.technical_points.sum())
        data = complete_replays(data, technical)
        stats["excluded_replays"] = len(games) - data.game_id.nunique()
    if data.empty:
        raise ValueError(f"No usable rows for {split}")
    stats.update(games=int(data.game_id.nunique()), rows=len(data),
                 first=str(data.game_date.min().date()), last=str(data.game_date.max().date()),
                 starts={str(k): int(v) for k, v in data.start_type.value_counts().items()})
    return data.sort_values(KEY).reset_index(drop=True), stats


def complete_replays(data, technical):
    """Reconcile final scores. Quarter starts see only points in completed periods."""
    keys = ["game_id", "period_no"]
    by_period = data.groupby(keys, as_index=False).agg(
        home_team_id=("home_team_id", "first"), away_team_id=("away_team_id", "first"),
        seconds=("duration_seconds", "sum"))
    for side in ("home", "away"):
        team = f"{side}_team_id"
        credited = data.offense_points.where(data.offense_team_id.eq(data[team]), 0)
        points = data.assign(scored=credited).groupby(keys).scored.sum()
        tech = technical.merge(by_period[keys + [team]], on=keys, validate="many_to_one")
        extra = tech.loc[tech.team_id.eq(tech[team])].groupby(keys).technical_points.sum()
        by_period["scored"] = (points + extra.reindex(points.index, fill_value=0)).to_numpy()
        grouped = by_period.groupby("game_id").scored
        by_period[f"{side}_before_period"] = grouped.cumsum() - by_period.scored
        by_period[f"{side}_total"] = grouped.transform("sum")
    data = data.merge(by_period.drop(columns=["scored", "home_team_id", "away_team_id"]),
                      on=keys, validate="many_to_one")
    opens = data.start_type.eq("period_start") & data.period_no.le(4)
    margin = (data.home_before_period - data.away_before_period) * np.where(data.is_home_offense, 1, -1)
    ok = (data.home_total.eq(data.home_final) & data.away_total.eq(data.away_final)
          & data.seconds.eq(np.where(data.period_no <= 4, 720, 300))
          & (~opens | (margin.eq(data.start_margin_offense) & data.start_seconds_remaining.eq(720)))
          & data.home_final.ne(data.away_final))
    four = opens.groupby(data.game_id).transform("sum").eq(4)
    unique = ~opens | opens.groupby([data.game_id, data.period_no]).transform("sum").eq(1)
    return data.loc[~data.game_id.isin(data.loc[~(ok & four & unique), "game_id"])].copy()


def state_from_row(row):
    if row.start_type != "period_start":
        raise ValueError("Only quarter starts have reconstructed scores")
    return dict(home_team_id=int(row.home_team_id), away_team_id=int(row.away_team_id),
                home_score=int(row.home_before_period), away_score=int(row.away_before_period),
                period=int(row.period_no), clock=int(row.start_seconds_remaining),
                offense_team_id=int(row.offense_team_id), start_type=row.start_type)
