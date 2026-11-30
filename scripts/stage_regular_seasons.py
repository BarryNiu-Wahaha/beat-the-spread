"""Stream the historical RDS snapshot once, writing bounded Parquet batches by season."""

import argparse
from collections import Counter
import json
from pathlib import Path
import subprocess

import pyarrow as pa
import pyarrow.parquet as pq


def rows(profile, table, schema, where=""):
    columns = ",".join(f"`{key}`" for key in schema.names)
    sql = f"SELECT JSON_ARRAY({columns}) FROM {table} {where}"
    command = ["mysql", f"--login-path={profile}", "--database=original_warehouse",
               "--default-character-set=utf8mb4", "--batch", "--skip-column-names",
               "--raw", "--quick", "--execute", sql]
    with subprocess.Popen(command, stdout=subprocess.PIPE) as proc:
        for line in proc.stdout:
            yield dict(zip(schema.names,json.loads(line)))
        if proc.wait():
            raise RuntimeError(f"RDS read failed for {table}")


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument("--output",type=Path,required=True)
    parser.add_argument("--login-path",required=True)
    args=parser.parse_args()
    root=args.output
    root.mkdir(parents=True,exist_ok=False)
    text,integer,number=pa.string(),pa.int64(),pa.float64()
    game=pa.schema([(k,text) for k in ("game_id","game_date","season_id","team_id_home","team_id_away")]+
                   [(k,number) for k in ("pts_home","pts_away","fta_home","fta_away","fga_home","fga_away","tov_home","tov_away")])
    team=pa.schema([("id",text),("abbreviation",text),("full_name",text)])
    event=pa.schema([(k,integer) for k in ("period","eventnum","eventmsgtype","eventmsgactiontype")]+
                    [(k,text) for k in ("game_id","score","pctimestring","player1_team_id","player3_team_id","homedescription","visitordescription","neutraldescription")])
    def convert(row,schema):
        return {k:str(v) if v is not None and schema.field(k).type==text else v for k,v in row.items()}
    games=[convert(r,game) for r in rows(args.login_path,"game",game,"WHERE season_type='Regular Season'")]
    seasons={g["game_id"]:g["season_id"] for g in games}
    assert len(seasons)==len(games)
    pq.write_table(pa.Table.from_pylist(games,schema=game),root/"game.parquet")
    teams=[convert(r,team) for r in rows(args.login_path,"team",team)]
    pq.write_table(pa.Table.from_pylist(teams,schema=team),root/"team.parquet")
    writers,buffers,counts={},{},Counter()
    def flush(season):
        if season not in writers:
            path=root/"events.parquet"/f"source_season={season}"
            path.mkdir(parents=True)
            writers[season]=pq.ParquetWriter(path/"events.parquet",event)
        writers[season].write_table(pa.Table.from_pylist(buffers[season],schema=event))
        buffers[season].clear()
    scanned=0
    try:
        for r in rows(args.login_path,"play_by_play",event):
            scanned+=1
            season=seasons.get(r["game_id"])
            if season:
                buffers.setdefault(season,[]).append(convert(r,event))
                counts[season]+=1
                if len(buffers[season])==16384:
                    flush(season)
            if scanned%1000000==0:
                print(f"Read {scanned:,} source events",flush=True)
        for season,buffer in buffers.items():
            if buffer:
                flush(season)
    finally:
        for writer in writers.values():
            writer.close()
    report=dict(scanned=scanned,regular_events=sum(counts.values()),games=len(games),by_season=dict(counts))
    (root/"manifest.json").write_text(json.dumps(report),encoding="utf-8")
    print(json.dumps(report),flush=True)


if __name__=="__main__":
    main()
