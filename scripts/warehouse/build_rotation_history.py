"""Build historical player exposure and as-of lineups from the private local extracts."""
import argparse
from collections import Counter
import json
from pathlib import Path

import pandas as pd
import pyarrow.dataset as ds

from scripts.warehouse.export_rotation_events import REPLAY
from scripts.warehouse.possession_features import possession_states
from scripts.warehouse.rotation_features import track_game
from scripts.warehouse.verify_possession_features import keyed, read


def save(frame, output, name, season):
    folder = output / name / f"season_id={season}"
    folder.mkdir(parents=True, exist_ok=False)
    frame.to_parquet(folder / "part.parquet", index=False, compression="zstd")


def season_tables(source, warehouse, events, schedule, season, output):
    where = ds.field("season_id") == season
    people = read(source / "players", where)
    if not set(people.game_id).issubset(schedule.game_id):
        raise ValueError("Player events outside the schedule")
    distinct = people.drop_duplicates()
    if distinct.duplicated(["game_id", "period", "eventnum"]).any():
        raise ValueError(f"Conflicting player event keys in {season}")
    projected = keyed(distinct)
    columns = ["game_id", "game_date", "home_team_id", "away_team_id"]
    games = read(warehouse / "dim_game", where, columns)
    audit = read(warehouse / "game_audit", where, ["game_id", "status", "possessions"])
    games = games.merge(audit, validate="one_to_one", on="game_id")
    games.game_date = games.game_date.astype(str)
    games = schedule.merge(games, validate="one_to_one", on=["game_id", "game_date"])
    if (len(games) != len(schedule) or not games.team_id_home.eq(games.home_team_id).all()
            or not games.team_id_away.eq(games.away_team_id).all()):
        raise ValueError("Warehouse and source schedule disagree")

    accepted = games.status.eq("accepted")
    ids = ds.field("game_id").isin(games.game_id[accepted])
    facts = keyed(read(warehouse / "fact_possession", where & ids))
    controls = keyed(read(events, (ds.field("source_season") == season) & ids
                          & ds.field("eventmsgtype").isin([5, 6, 9])))
    totals, boundaries = [], []
    for game in games.itertuples(index=False):
        gid = game.game_id
        teams = (game.home_team_id, game.away_team_id)
        starts = facts.get(gid, [])
        live, shots, minutes, errors = track_game(teams, projected.get(gid, []), starts)
        if gid != REPLAY:
            for team, fga in zip(teams, (game.fga_home, game.fga_away), strict=True):
                counts = shots[team]
                seconds = minutes[team]
                shots_ok = sum(counts.values()) == fga and fga > 0
                minutes_ok = not errors[team] and sum(seconds.values()) == int(game.team_minutes) * 60
                totals.append(dict(game_id=gid, game_date=game.game_date, team_id=team,
                                   shots_ok=shots_ok, minutes_ok=minutes_ok,
                                   reason="" if minutes_ok else next(iter(errors[team]), "minutes_mismatch"),
                                   shot_ids=sorted(counts) if shots_ok else [],
                                   attempts=[counts[p] for p in sorted(counts)] if shots_ok else [],
                                   minute_ids=sorted(seconds) if minutes_ok else [],
                                   seconds=[seconds[p] for p in sorted(seconds)] if minutes_ok else []))
        if game.status != "accepted":
            continue
        if len(starts) != game.possessions:
            raise ValueError("Accepted game has incomplete starts")
        try:
            states = list(possession_states(game, starts, controls.get(gid, [])))
        except (KeyError, ValueError) as exc:
            raise ValueError(f"Source boundary issue in {gid}") from exc
        for state in states:
            _, _, period, event, seq, _, _, _, _, _, timeout, _, steal, end_credit, _, _, during = state
            at_start = live[period, event]
            boundaries.append(dict(game_id=gid, period_no=period, start_event=event, seq=seq,
                                   after_timeout=timeout, start_credit=steal, end_credit=end_credit,
                                   timeout_during=during, home_five=at_start[teams[0]],
                                   away_five=at_start[teams[1]]))
    team = pd.DataFrame(totals)
    context = pd.DataFrame(boundaries)
    if (len(context) != games.loc[accepted, "possessions"].sum()
            or context.duplicated(["game_id", "period_no", "start_event"]).any()
            or team.duplicated(["game_id", "team_id"]).any()):
        raise ValueError("Duplicate or missing output")
    save(team, output, "exposure", season)
    save(context, output, "starts", season)
    home = context.home_five.str.len().eq(5)
    away = context.away_five.str.len().eq(5)
    return dict(season=season, input_rows=len(people), duplicate_rows=len(people) - len(distinct),
                substitutions=int(distinct.kind.eq(8).sum()), team_games=len(team),
                shots_ok=int(team.shots_ok.sum()), minutes_ok=int(team.minutes_ok.sum()),
                issues=dict(Counter(team.loc[~team.minutes_ok, "reason"])),
                accepted_games=int(accepted.sum()), starts=len(context),
                both_known=int((home & away).sum()), sides_known=int(home.sum()+away.sum()))


def build(source, warehouse, events, output):
    info = json.loads((source / "source.json").read_text())
    schedule = pd.read_parquet(source / "schedule.parquet")
    fixture = pd.read_parquet(source / "fixture.parquet")
    if (len(schedule) != info["games"] or fixture.game_id.tolist() != [REPLAY]
            or schedule.game_id.eq(REPLAY).any() or schedule.game_id.duplicated().any()):
        raise ValueError("Expected an isolated replay and distinct games")
    output.mkdir(parents=True, exist_ok=False)
    results = []
    combined = pd.concat([schedule, fixture], ignore_index=True)
    for season, games in combined.groupby("season_id"):
        season = int(season)
        result = season_tables(source, warehouse, events, games, season, output)
        if result["input_rows"] != info["by_season"][str(season)]:
            raise ValueError("Player extract readback failed")
        print(result, flush=True)
        results.append(result)
    if (sum(s["input_rows"] for s in results) != info["event_rows"]
            or sum(s["team_games"] for s in results) != 2 * info["games"]):
        raise ValueError("Feature rows disagree with source")
    (output / "audit.json").write_text(json.dumps(results, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("source", "warehouse", "events", "output"):
        parser.add_argument("--" + name, type=Path, required=True)
    build(**vars(parser.parse_args()))
