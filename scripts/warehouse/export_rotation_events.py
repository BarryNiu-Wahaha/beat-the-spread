"""Project the minimum NBA player events required for historical lineup reconstruction."""
import argparse
import json
from pathlib import Path
import sqlite3

import pandas as pd
import pyarrow as pa
import pyarrow.parquet as pq


# Earlier seasons are separate from both the v3 test and the 2023 holdout.
HISTORY = """season_type = 'Regular Season' AND
    ((CAST(season_id AS INT) BETWEEN 22006 AND 22011) OR
     (CAST(season_id AS INT) BETWEEN 22019 AND 22022 AND game_date < '2023-03-01'))"""
REPLAY = "0022201224"
SCHEDULE = f"""SELECT game_id, game_date, season_id, team_id_home, team_id_away,
                 min AS team_minutes, fga_home, fga_away
              FROM game WHERE {HISTORY} ORDER BY game_date, game_id"""
EVENTS = f"""
SELECT game_id, period, eventnum, eventmsgtype AS kind, pctimestring AS clock,
       CAST(player1_team_id AS INT) AS team, CAST(player1_id AS INT) AS player,
       CAST(player2_team_id AS INT) AS team2, CAST(player2_id AS INT) AS player2,
       CAST(player3_team_id AS INT) AS team3, CAST(player3_id AS INT) AS player3
FROM play_by_play
WHERE eventmsgtype IN (1,2,3,4,5,8,10)
  AND game_id IN (SELECT game_id FROM game WHERE {HISTORY} OR game_id = ?)"""


def extract(database, output):
    output.mkdir(parents=True, exist_ok=False)
    with sqlite3.connect(database.resolve().as_uri() + "?mode=ro", uri=True) as db:
        db.execute("PRAGMA query_only=ON")
        schedule = pd.read_sql_query(SCHEDULE, db)
        if schedule.game_id.duplicated().any() or schedule.isna().any().any():
            raise ValueError("Schedule has duplicate games or missing box totals")
        schedule["game_date"] = schedule.game_date.str[:10]
        for field in schedule.columns.difference(["game_id", "game_date"]):
            schedule[field] = schedule[field].astype("int64")
        # Only the replay's identifiers are known to the pregame builder.
        fixture = pd.read_sql_query(
            "SELECT game_id, game_date, season_id, team_id_home, team_id_away FROM game WHERE game_id=?",
            db, params=(REPLAY,))
        if len(fixture) != 1 or REPLAY in set(schedule.game_id):
            raise ValueError("Expected one isolated replay")
        fixture["game_date"] = fixture.game_date.str[:10]
        for field in ("season_id", "team_id_home", "team_id_away"):
            fixture[field] = fixture[field].astype("int64")
        fixture.to_parquet(output / "fixture.parquet", index=False)
        schedule.to_parquet(output / "schedule.parquet", index=False)
        seasons = pd.concat([schedule, fixture]).set_index("game_id").season_id
        counts = {}
        for i, events in enumerate(pd.read_sql_query(EVENTS, db, params=(REPLAY,), chunksize=150000)):
            for field in ("team", "player", "team2", "player2", "team3", "player3"):
                events[field] = events[field].fillna(0).astype("int64")
            events["season_id"] = events.game_id.map(seasons)
            if events.isna().any().any():
                raise ValueError("Missing event key or clock")
            for season, frame in events.groupby("season_id"):
                folder = output / "players" / f"season_id={int(season)}"
                folder.mkdir(parents=True, exist_ok=True)
                table = pa.Table.from_pandas(frame.drop(columns="season_id"), preserve_index=False)
                pq.write_table(table, folder / f"part-{i:04d}.parquet", compression="snappy")
                counts[int(season)] = counts.get(int(season), 0) + len(frame)
    if set(counts) != set(seasons):
        raise ValueError("Incomplete player event coverage")
    result = dict(games=len(schedule), replay=REPLAY, event_rows=sum(counts.values()), by_season=counts)
    (output / "source.json").write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    print(result)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--database", type=Path, default=Path("data/raw/nba.sqlite"))
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    extract(args.database, args.output)
