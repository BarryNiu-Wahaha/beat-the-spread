"""Create private chronological inputs for the calibration study from audited Parquet."""
import argparse
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path

import numpy as np
import pandas as pd
import pyarrow.dataset as ds

from scripts.warehouse.possession_features import possession_states
from scripts.warehouse.verify_possession_features import keyed, read

PROTOCOL = Path(__file__).resolve().parents[2] / "data/metadata/calibration_v5_protocol.json"
PLAN = json.loads(PROTOCOL.read_text(encoding="utf-8"))
LOCK = PROTOCOL.with_name("calibration_v5_lock.json")


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def schedule(warehouse, season):
    where = ds.field("season_id") == season
    games = read(warehouse / "dim_game", where,
                 ["game_id", "game_date", "season_id", "home_team_id", "away_team_id"])
    audit = read(warehouse / "game_audit", where, ["game_id", "status", "possessions"])
    games = games.merge(audit, on="game_id", validate="one_to_one")
    if len(games) != len(audit):
        raise ValueError("Game audit missing from schedule")
    # Parquet represents the source's whole-second dates as milliseconds.
    games["game_date"] = pd.to_datetime(games.game_date).dt.as_unit("ms")
    return games.loc[games.status.eq("accepted")].sort_values(["game_date", "game_id"])


def reconstruct(games, facts, controls):
    """Validate the boundary chain per game before emitting any start from that game."""
    by_game = keyed(facts)
    events = keyed(controls)
    starts, issues = [], Counter()
    for game in games.itertuples(index=False):
        try:
            states = list(possession_states(game, by_game[game.game_id], events.get(game.game_id, [])))
        except ValueError as error:
            issues[str(error)] += 1
            continue
        for state in states:
            gid, _, period, event, seq, _, _, _, _, _, timeout, _, credit, end, _, _, during = state
            starts.append((gid, period, event, seq, timeout, credit, end, during))
    keys = ["game_id", "period_no", "start_event"]
    cols = keys + ["seq", "after_timeout", "start_credit", "end_credit", "timeout_during"]
    states = pd.DataFrame(starts, columns=cols)
    rows = facts.merge(states, on=keys, validate="one_to_one")
    if len(rows) != len(states) or rows.game_id.nunique() + sum(issues.values()) != len(games):
        raise ValueError("Missing starts or games")
    labels = ["game_id", "game_date", "home_team_id", "away_team_id"]
    rows = rows.merge(games[labels], on="game_id", validate="many_to_one")
    rows["defense_team_id"] = np.where(rows.is_home_offense, rows.away_team_id, rows.home_team_id)
    rows = rows.sort_values(["game_date", "game_id", "seq"]).reset_index(drop=True)
    if not rows.groupby("game_id").cumcount().eq(rows.seq).all():
        raise ValueError("Out-of-order possession")
    rows["previous_seconds"] = rows.groupby(["game_id", "period_no"]).duration_seconds.shift()
    # The v4 team-only model intentionally uses no player signal.
    rows["leader_on"] = np.nan
    return rows, dict(issues)


def prepare(warehouse, events, output, stage):
    if stage == "test" and not LOCK.is_file():
        raise ValueError("Freeze the calibration map before preparing test outcomes")
    seasons = [*PLAN["history"], PLAN["fit"], PLAN["validation"]] if stage == "development" else [PLAN["test"]]
    output.mkdir(parents=True, exist_ok=False)
    report = []
    for season in seasons:
        games = schedule(warehouse, season)
        accepted = len(games)
        if season == PLAN["test"]:
            games = games.loc[games.game_date.lt(PLAN["blind_from"])]
        ids = ds.field("game_id").isin(games.game_id.to_list())
        facts = read(warehouse / "fact_possession", ids & (ds.field("season_id") == season))
        if not facts.groupby("game_id").size().reindex(games.game_id).eq(games.possessions.to_numpy()).all():
            raise ValueError("Fact count disagrees with game audit")
        where = (ids & (ds.field("source_season") == season) & ds.field("eventmsgtype").isin([5, 6, 9]))
        controls = read(events, where)
        rows, issues = reconstruct(games, facts, controls)
        destination = output / f"{season}.parquet"
        rows.to_parquet(destination, index=False, compression="zstd")
        if not pd.read_parquet(destination).equals(rows):
            raise ValueError("Parquet round trip failed")
        record = dict(season=season, accepted=accepted, reserved=accepted - len(games),
                      excluded=issues, games=rows.game_id.nunique(), starts=len(rows),
                      first=str(rows.game_date.min().date()), last=str(rows.game_date.max().date()),
                      sha256=digest(destination))
        report.append(record)
        print(record, flush=True)
    (output / "inputs.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("warehouse", "events", "output"):
        parser.add_argument("--" + name, type=Path, required=True)
    parser.add_argument("--stage", choices=("development", "test"), required=True)
    prepare(**vars(parser.parse_args()))
