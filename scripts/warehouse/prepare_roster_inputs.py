"""Join each possession to earlier games' reconciled minutes and shot shares."""
import argparse
from collections import Counter
import json
from pathlib import Path

import numpy as np
import pandas as pd
import pyarrow.dataset as ds

from scripts.warehouse.export_rotation_events import REPLAY
from scripts.warehouse.verify_possession_features import read


def shares(games, ids, amounts):
    totals = Counter()
    for game in games:
        players = getattr(game, ids)
        if len(players):
            totals.update(dict(zip(players, getattr(game, amounts), strict=True)))
    total = sum(totals.values())
    return {int(p): n / total for p, n in totals.items()} if total else {}


def overlap(current, old):
    if not current or not old:
        return np.nan
    return sum(min(w, old.get(p, 0)) for p, w in current.items())


def team_history(exposure):
    """Current team-game keys map to pregame summaries. The target never enters its window."""
    lookup = {}
    for team, frame in exposure.groupby("team_id"):
        previous = {}
        for season, part in frame.groupby("season_id", observed=True):
            games = list(part.sort_values("game_date").itertuples(index=False))
            # Never bridge the gap between the two historical blocks.
            prior = previous.get(int(season) - 1, ({}, {}))
            for i, game in enumerate(games):
                recent = games[max(0, i - 10):i]
                if recent and recent[-1].game_date >= game.game_date:
                    raise ValueError("Ambiguous or future team game")
                shot = shares(recent, "shot_ids", "attempts") if sum(g.shots_ok for g in recent) >= 3 else {}
                mins = shares(recent, "minute_ids", "seconds") if sum(g.minutes_ok for g in recent) >= 3 else {}
                shot_overlap = overlap(shot, prior[0])
                minute_overlap = overlap(mins, prior[1])
                valid = [n for n in (shot_overlap, minute_overlap) if np.isfinite(n)]
                lookup[game.game_id, team] = dict(
                    games_before=i, prior_date=recent[-1].game_date if recent else None,
                    continuity=sum(valid) / len(valid) if valid else np.nan,
                    shot_overlap=shot_overlap, minute_overlap=minute_overlap,
                    shot=shot, minutes=mins, top=max(shot.values(), default=np.nan))
            previous[int(season)] = (shares(games, "shot_ids", "attempts"),
                                     shares(games, "minute_ids", "seconds"))
    return lookup


def five_features(five, profile):
    if len(five) == 0:
        return np.nan, np.nan, np.nan
    if len(set(five)) != 5 or len(five) != 5:
        raise ValueError("Expected a known five or an unknown lineup")
    shots, minutes = profile["shot"], profile["minutes"]
    load = sum(shots.get(p, 0.) for p in five) if shots else np.nan
    usage = sum(minutes.get(p, 0.) for p in five) if minutes else np.nan
    has_leader = float(any(shots.get(p, 0.) == profile["top"] for p in five)) if shots else np.nan
    return load, usage, has_leader


def add_observed(frame, lookup):
    result = []
    cols = ["game_id", "offense_team_id", "defense_team_id", "is_home_offense", "home_five", "away_five"]
    for gid, attack, defense, home, first, second in frame[cols].itertuples(index=False, name=None):
        off = lookup[gid, attack]
        opp = lookup[gid, defense]
        active = five_features(first if home else second, off)
        opposing = five_features(second if home else first, opp)
        result.append((*active, *opposing, off["top"], off["continuity"], opp["continuity"],
                       off["games_before"], opp["games_before"]))
    names = ["shot_load", "minute_load", "leader_on", "def_shot_load", "def_minute_load",
             "def_leader_on", "shot_concentration", "continuity", "def_continuity",
             "games_before", "def_games_before"]
    frame[names] = pd.DataFrame(result, index=frame.index, columns=names)
    return frame.drop(columns=["home_five", "away_five"])


def prepare(warehouse, source, rotations, output):
    check = json.loads((rotations / "audit.json").read_text())
    team = read(rotations / "exposure")
    if team.duplicated(["game_id", "team_id"]).any() or len(team) != sum(s["team_games"] for s in check):
        raise ValueError("Invalid team-game membership")
    schedule = pd.read_parquet(source / "schedule.parquet").set_index("game_id")
    for r in team.itertuples(index=False):
        g = schedule.loc[r.game_id]
        if g.game_date != r.game_date or int(g.season_id) != r.season_id:
            raise ValueError("Invalid date or season")
        expected = {g.team_id_home: g.fga_home, g.team_id_away: g.fga_away}[r.team_id]
        if r.shots_ok != (sum(r.attempts) == expected) or r.minutes_ok != (sum(r.seconds) == 60 * g.team_minutes):
            raise ValueError("Prior player totals disagree with box")
    if not team.groupby("game_id").size().eq(2).all() or set(team.game_id) != set(schedule.index):
        raise ValueError("Incomplete team schedule")
    lookup = team_history(team)
    output.mkdir(parents=True, exist_ok=False)
    dates = [dict(game_id=gid, team_id=t, **{k: v for k, v in data.items() if k not in ("shot", "minutes")})
             for (gid, t), data in lookup.items()]
    pd.DataFrame(dates).to_parquet(output / "pregame.parquet", index=False)
    summary = []
    for record in check:
        season = record["season"]
        where = ds.field("season_id") == season
        starts = read(rotations / "starts", where)
        if len(starts) != record["starts"] or starts.game_id.nunique() != record["accepted_games"]:
            raise ValueError("Incomplete lineup history")
        starts = starts.loc[starts.game_id.ne(REPLAY)]
        accepted = where & ds.field("game_id").isin(starts.game_id.unique())
        facts = read(warehouse / "fact_possession", accepted)
        keys = ["game_id", "period_no", "start_event", "season_id"]
        rows = facts.merge(starts, on=keys, validate="one_to_one")
        if len(rows) != len(facts) or len(rows) != len(starts):
            raise ValueError("Possession boundary join failed")
        games = read(warehouse / "dim_game", accepted, ["game_id", "game_date", "home_team_id", "away_team_id"])
        rows = rows.merge(games, on="game_id", validate="many_to_one")
        rows["game_date"] = pd.to_datetime(rows.game_date)
        rows["defense_team_id"] = np.where(rows.is_home_offense, rows.away_team_id, rows.home_team_id)
        rows = rows.sort_values(["game_date", "game_id", "seq"]).reset_index(drop=True)
        if not rows.groupby("game_id").cumcount().eq(rows.seq).all():
            raise ValueError("Missing or duplicate sequence number")
        # A lag is computed before filtering training outcomes or zero-clock rows.
        rows["previous_seconds"] = rows.groupby(["game_id", "period_no"]).duration_seconds.shift()
        rows = add_observed(rows, lookup)
        rows.to_parquet(output / f"{season}.parquet", compression="zstd", index=False)
        summary.append(dict(season=season, starts=len(rows), games=rows.game_id.nunique(),
                            shot_load=int(rows.shot_load.notna().sum()), minute_load=int(rows.minute_load.notna().sum()),
                            continuity=int(rows.continuity.notna().sum())))
        print(summary[-1], flush=True)
    (output / "coverage.json").write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("warehouse", "source", "rotations", "output"):
        parser.add_argument("--" + name, type=Path, required=True)
    prepare(**vars(parser.parse_args()))
