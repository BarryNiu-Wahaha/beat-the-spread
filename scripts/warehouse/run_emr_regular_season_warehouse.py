"""Rebuild regular-season warehouse partitions and verify them against the pilot."""

import argparse
import json
from uuid import uuid4

from pyspark import StorageLevel
from pyspark.sql import SparkSession, functions as F
import possession_reconstruction as rules


def main():
    parser = argparse.ArgumentParser()
    for name in ("input", "output", "baseline"):
        parser.add_argument("--"+name, required=True)
    parser.add_argument("--season", help="Rebuild one season into a new output directory")
    args = parser.parse_args()
    spark = SparkSession.builder.appName("NBA regular seasons warehouse").getOrCreate()
    spark.conf.set("spark.sql.sources.partitionColumnTypeInference.enabled","false")
    stage = "hdfs:///user/hadoop/nba-regular/"+uuid4().hex
    root = args.output.rstrip("/")
    manifest = json.loads(spark.read.text(args.input+"/manifest.json").first().value)
    games = spark.read.parquet(args.input+"/game.parquet")
    events = spark.read.parquet(args.input+"/events.parquet")
    if args.season:
        games = games.filter(F.col("season_id")==args.season)
        events = events.filter(F.col("source_season")==args.season)
    events.write.parquet(stage)
    events = spark.read.parquet(stage)
    games = games.cache()
    partitions = 12 if args.season else 192
    # Each key is one game; season is included so the output can be rebuilt independently.
    game_rows = games.rdd.keyBy(lambda r:(r.season_id,r.game_id))
    event_rows = events.rdd.keyBy(lambda r:(r.source_season,r.game_id))
    work = (game_rows.cogroup(event_rows,partitions)
            .map(lambda item:rules.evaluate((item[0][1],item[1])))
            .persist(StorageLevel.DISK_ONLY))
    expected = games.count()
    assert expected>0 and (args.season or expected==manifest["games"])
    dim = games.selectExpr("game_id","season_id","to_date(game_date) game_date",
                           "cast(split_part(team_id_home,'.',1) as bigint) home_team_id",
                           "cast(split_part(team_id_away,'.',1) as bigint) away_team_id",
                           "cast(pts_home as int) home_final","cast(pts_away as int) away_final")
    def write(name,df,seasonal=True):
        writer=df.repartition("season_id").write.partitionBy("season_id") if seasonal else df.coalesce(1).write
        writer.parquet(root+"/"+name)
    def read(name):
        return spark.read.parquet(root+"/"+name)
    audit=spark.createDataFrame(work.map(lambda r:r[0]),rules.AUDIT_SCHEMA)
    write("game_audit",audit)
    for name,index,schema in [("fact_possession",1,rules.FACT_SCHEMA),
                              ("fact_technical_ft",2,rules.TECH_SCHEMA),
                              ("excluded_segments",3,rules.GAP_SCHEMA)]:
        df=spark.createDataFrame(work.flatMap(lambda r:r[index]),schema)
        df=df.join(F.broadcast(dim.select("game_id","season_id","home_team_id")),"game_id")
        if index==1:
            df=df.withColumn("is_home_offense",F.col("offense_team_id")==F.col("home_team_id")).withColumn("rule_version",F.lit("batch_v3"))
        write(name,df.drop("home_team_id"))
    work.unpersist()
    write("dim_game",dim)
    write("dim_date",dim.select("game_date").distinct().selectExpr("game_date","year(game_date) calendar_year","month(game_date) calendar_month"),False)
    teams=spark.read.parquet(args.input+"/team.parquet").selectExpr("cast(id as bigint) team_id","abbreviation","full_name")
    team_keys=dim.selectExpr("home_team_id team_id").union(dim.selectExpr("away_team_id team_id")).union(teams.select("team_id")).distinct()
    write("dim_team",team_keys.join(teams,"team_id","left"),False)
    audit=read("game_audit")
    facts=read("fact_possession")
    assert audit.count()==expected==audit.select("game_id").distinct().count()
    assert games.select("game_id","season_id").exceptAll(audit.select("game_id","season_id")).count()==0
    by_season={r.season_id:r.events for r in audit.groupBy("season_id").agg(F.sum("events").alias("events")).collect()}
    assert all(total==manifest["by_season"].get(season,0) for season,total in by_season.items())
    counts=facts.groupBy("game_id").count()
    assert audit.join(counts,"game_id","full").where("possessions is null or possessions <> coalesce(count,0)").count()==0
    baseline_audit=spark.read.parquet(args.baseline+"/game_audit")
    if args.season:
        baseline_audit=baseline_audit.filter(F.col("season_id")==args.season)
    baseline_ids=F.broadcast(baseline_audit.select("game_id"))
    def compare(frame,reference):
        saved=frame.join(baseline_ids,"game_id").select(*reference.columns)
        assert not reference.exceptAll(saved).take(1) and not saved.exceptAll(reference).take(1)
    compare(audit,baseline_audit)
    reference=spark.read.parquet(args.baseline+"/fact_possession").join(baseline_ids,"game_id")
    compare(facts,reference)
    summary=audit.groupBy("season_id","status").agg(F.count("*").alias("games"),F.sum("events").alias("events"),F.sum("possessions").alias("possessions"))
    write("season_summary",summary)
    totals=[r.asDict() for r in summary.groupBy("status").agg(*[F.sum(c).alias(c) for c in ("games","events","possessions")]).collect()]
    report=dict(output=root,source_events_scanned=manifest["scanned"],regular_events=sum(by_season.values()),games=expected,seasons=len(by_season),baseline_games=baseline_audit.count(),baseline_possessions=reference.count(),status=totals)
    spark.createDataFrame([(json.dumps(report),)],["value"]).coalesce(1).write.text(root+"/verified")
    spark.stop()


if __name__=="__main__":
    main()
