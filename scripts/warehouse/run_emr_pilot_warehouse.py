"""Build and verify the 0029600012 Spark warehouse pilot from raw NBA tables."""

import argparse
import getpass
import hashlib
import json
import os
from pathlib import Path
import re
import sys
from uuid import uuid4

from pyspark import SparkFiles
from pyspark.sql import SparkSession, functions as F


GAME = "0029600012"
# SHA-256 of all columns, in MySQL table order, TSV rows ordered by period/start.
RDS_DIGEST = "a96384d83aa13d6000a50d09b50e74e642b1dc34f6f91a26e08d9fa9095c07f6"
SOURCE = {
    "game": ("game_id, game_date, season_id, season_type, team_id_home, team_id_away, "
             "pts_home, pts_away", f"game_id='{GAME}' AND season_type='Regular Season'"),
    "team": ("id, abbreviation, full_name", "1=1"),
    "play_by_play": ("game_id, period, eventnum, pctimestring, eventmsgtype, eventmsgactiontype, "
                     "player1_team_id, homedescription, visitordescription, neutraldescription, score",
                     f"game_id='{GAME}'"),
}


def read_source(spark, args):
    if args.input_parquet:
        return {name: spark.read.parquet(f"{args.input_parquet}/{name}") for name in SOURCE}
    if not re.fullmatch(r"[A-Za-z0-9.-]+", args.db_host):
        raise ValueError("Expected the RDS hostname")
    user = args.db_user
    if args.secret_id:
        import boto3
        secret = boto3.client("secretsmanager", region_name="us-east-1").get_secret_value(SecretId=args.secret_id)
        credentials = json.loads(secret["SecretString"])
        user, password = credentials["username"], credentials["password"]
    else:
        if not user:
            raise ValueError("Supply --db-user or --secret-id for JDBC")
        password = os.environ.get("NBA_RDS_PASSWORD")
        if not password and not sys.stdin.isatty():
            raise ValueError("An unattended JDBC run requires --secret-id or a securely supplied NBA_RDS_PASSWORD")
        password = password or getpass.getpass("RDS password: ")
    url = f"jdbc:mysql://{args.db_host}:3306/original_warehouse?sslMode=VERIFY_IDENTITY"
    reader = (spark.read.format("jdbc").option("url", url)
              .option("driver", "com.mysql.cj.jdbc.Driver")
              .option("user", user).option("password", password))
    if args.truststore:
        reader = (reader.option("trustCertificateKeyStoreUrl", f"file:{args.truststore}")
                  .option("trustCertificateKeyStoreType", "PKCS12")
                  .option("trustCertificateKeyStorePassword", "changeit"))
    return {name: reader.option("query", f"SELECT {cols} FROM {name} WHERE {where}").load()
            for name, (cols, where) in SOURCE.items()}


def build_tables(spark, raw, sql_file):
    for name, frame in raw.items():
        frame.createOrReplaceTempView(f"src_{name}")
    game = spark.sql(f"""
        SELECT game_id, to_date(game_date) game_date, cast(season_id as string) season_id, season_type,
               cast(split_part(cast(team_id_home as string), '.', 1) as bigint) home_team_id,
               cast(split_part(cast(team_id_away as string), '.', 1) as bigint) away_team_id,
               cast(pts_home as int) home_final, cast(pts_away as int) away_final
        FROM src_game WHERE game_id='{GAME}' AND season_type='Regular Season'
    """)
    games = game.collect()
    if len(games) != 1 or (games[0].home_final, games[0].away_final) != (96, 82):
        raise ValueError("Expected one pilot game, final score 96-82")
    game.createOrReplaceTempView("dim_game")
    team = spark.sql("SELECT cast(id as bigint) team_id, abbreviation, full_name FROM src_team")
    ids = [r.team_id for r in team.select("team_id").collect()]
    if None in ids or len(ids) != len(set(ids)) or not {games[0].home_team_id, games[0].away_team_id} <= set(ids):
        raise ValueError("Duplicate or missing team dimension key")
    date = game.selectExpr("game_date", "year(game_date) calendar_year", "month(game_date) calendar_month")
    events = spark.sql(f"""
        SELECT game_id, cast(period as int) period_no, cast(eventnum as int) event_no,
            CASE WHEN pctimestring RLIKE '^[0-9]{{1,2}}:[0-5][0-9]$' THEN
                60*cast(split_part(pctimestring, ':', 1) as int)+cast(split_part(pctimestring, ':', 2) as int)
            END clock_seconds, cast(eventmsgtype as int) event_type, cast(eventmsgactiontype as int) action_type,
            cast(split_part(cast(player1_team_id as string), '.', 1) as bigint) actor_team_id,
            homedescription home_text, visitordescription away_text, neutraldescription neutral_text,
            nullif(trim(score),'') score_text
        FROM src_play_by_play WHERE game_id='{GAME}'
    """).cache()
    if events.count() != 466 or events.select("period_no","event_no").distinct().count() != 466:
        raise ValueError("Pilot requires 466 uniquely keyed events")
    if events.where("period_no is null or event_no is null or clock_seconds is null or "
                    "period_no not between 1 and 4 or clock_seconds not between 0 and 720").take(1):
        raise ValueError("Invalid pilot event key or clock")
    events.createOrReplaceTempView("fact_event")
    reconstructed = spark.sql(Path(sql_file).read_text(encoding="utf-8"))
    fact = reconstructed.select(F.lit(GAME).alias("game_id"), "*").cache()
    verify_fact(fact)
    return {"dim_team": team, "dim_game": game, "dim_date": date, "fact_possession": fact}


def verify_fact(frame):
    rows = frame.orderBy("period_no", "start_event").collect()
    payload = "".join("\t".join(map(str, row)) + "\n" for row in rows)
    if len(rows) != 188 or hashlib.sha256(payload.encode()).hexdigest() != RDS_DIGEST:
        raise ValueError("Spark possessions differ from the verified RDS rows")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--db-host")
    source.add_argument("--input-parquet", help="Snapshot of the three raw pilot tables")
    parser.add_argument("--db-user")
    parser.add_argument("--secret-id", help="Existing us-east-1 secret with username and password, readable by EMR")
    parser.add_argument("--truststore", help="Executor-local path to public RDS CA truststore")
    parser.add_argument("--work", required=True, help="HDFS working prefix")
    parser.add_argument("--output", required=True, help="S3 warehouse pilot prefix")
    args = parser.parse_args()
    spark = SparkSession.builder.appName("NBA possession warehouse pilot").getOrCreate()
    try:
        sql_file = Path(__file__).resolve().with_name("pilot_possession_query.sql")
        if not sql_file.is_file():
            sql_file = Path(SparkFiles.get(sql_file.name))
        if not sql_file.is_file():
            raise FileNotFoundError(
                "Place pilot_possession_query.sql alongside the driver or distribute it via --files"
            )
        run = uuid4().hex
        work = f"{args.work.rstrip('/')}/{run}"
        output = f"{args.output.rstrip('/')}/{run}"
        staged = {}
        for name, frame in read_source(spark, args).items():
            path = f"{work}/{name}"
            frame.write.parquet(path)
            staged[name] = spark.read.parquet(path)
        tables = build_tables(spark, staged, sql_file)
        counts = {}
        for name, table in tables.items():
            path = f"{output}/{name}"
            table.write.parquet(path)
            saved = spark.read.parquet(path)
            if name == "fact_possession":
                verify_fact(saved)
            elif set(saved.collect()) != set(table.collect()) or saved.count() != table.count():
                raise ValueError(f"Dimension read-back differs: {name}")
            counts[name] = saved.count()
        manifest = json.dumps(dict(game_id=GAME, rows=counts, input_events=466,
                                   rule_version="full_game_v1", fact_sha256=RDS_DIGEST, output=output))
        spark.sql("SELECT 1").select(F.lit(manifest).alias("value")).write.text(f"{output}/verified")
        print(manifest, flush=True)
    finally:
        spark.stop()


if __name__ == "__main__":
    main()
