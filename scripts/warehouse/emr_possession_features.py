"""Build point-in-time feature tables from the audited warehouse and a minimal box-score extract."""
import argparse
import json

from pyspark.sql import SparkSession, functions as F

import possession_features as features

BATCH = "regular-20261129-mx2nzjyg"
BASE = "s3://draftkings-datalake/nba-sim"
WAREHOUSE = BASE + "/warehouse/regular-season/" + BATCH


def game_states(item):
    gid, (game, (facts, events)) = item
    try:
        return list(features.possession_states(game, list(facts), events))
    except Exception as error:
        raise ValueError(f"Invalid game {gid}: {error}") from error


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", required=True)
    root = parser.parse_args().root.rstrip("/")
    if not root.startswith(BASE + "/warehouse/possession-features/"):
        raise ValueError("Expected a unique study prefix")
    spark = SparkSession.builder.appName("NBA prior team form and possession state").getOrCreate()
    spark.conf.set("spark.sql.shuffle.partitions", "32")
    spark.conf.set("spark.sql.session.timeZone", "UTC")
    def source(name):
        return spark.read.parquet(WAREHOUSE + "/" + name).filter(F.col("season_id").between(22013, 22022))

    # The prior-study holdout is never used as a training or scoring game.
    # Dallas is a separate replay fixture. Its pregame snapshot is prepared locally.
    games = source("dim_game").select("game_id", "season_id", "home_team_id", "away_team_id", "game_date")
    games = games.where((F.col("game_date") < "2023-03-01") | (F.col("game_id") == "0022201224"))
    history = games.where(F.col("game_date") < "2023-03-01")
    box = spark.read.parquet(root + "/inputs/team_totals.parquet")
    if box.count() != history.count() or box.select("game_id").distinct().count() != box.count():
        raise ValueError("Box schedule count or uniqueness mismatch")
    joined = box.alias("b").join(history.alias("g"), "game_id")
    valid = (F.col("b.team_id_home") == F.col("g.home_team_id")) & (F.col("b.team_id_away") == F.col("g.away_team_id"))
    if joined.where(valid & (F.col("b.game_date") == F.col("g.game_date").cast("string")) &
                    (F.col("b.season_id") == F.col("g.season_id"))).count() != box.count():
        raise ValueError("Box dates or team identities disagree with warehouse")
    form = box.rdd.flatMap(features.team_rows).groupByKey(24).flatMap(features.team_history)
    spark.createDataFrame(form, features.FORM_SCHEMA).repartition("season_id").write.partitionBy(
        "season_id").parquet(root + "/team_form")

    accepted = source("game_audit").where("status='accepted'").select("game_id", "season_id", "possessions")
    targets = games.join(accepted, ["game_id", "season_id"]).cache()
    ids = F.broadcast(targets.select("game_id"))
    facts = source("fact_possession").join(ids, "game_id", "left_semi")
    events = (spark.read.parquet(BASE + "/input/" + BATCH + "/events.parquet")
              .filter(F.col("source_season").between(22013, 22022) & F.col("eventmsgtype").isin(5, 6, 9))
              .join(ids, "game_id", "left_semi"))
    def keyed(frame):
        return frame.rdd.keyBy(lambda row: row.game_id)
    boundaries = keyed(facts).cogroup(keyed(events), 64)
    states = keyed(targets).join(boundaries, 64).flatMap(game_states)
    spark.createDataFrame(states, features.LIVE_SCHEMA).repartition("season_id").write.partitionBy(
        "season_id").parquet(root + "/possession_context")

    saved = spark.read.parquet(root + "/possession_context").cache()
    forms = spark.read.parquet(root + "/team_form").cache()
    if forms.count() != 2 * box.count() or forms.where("prior_date >= game_date").take(1):
        raise ValueError("Pregame time check failed")
    if forms.groupBy("game_id", "team_id").count().where("count != 1").take(1):
        raise ValueError("Duplicate team game")
    if saved.groupBy("game_id", "period_no", "start_event").count().where("count != 1").take(1):
        raise ValueError("Duplicate feature key")
    counts = saved.groupBy("game_id").count()
    if targets.join(counts, "game_id", "full").where(
            "possessions is null or count is null or possessions != count").take(1):
        raise ValueError("Saved features do not match warehouse audits")
    summary = saved.groupBy("season_id").agg(
        F.count("*").alias("starts"), F.countDistinct("game_id").alias("games"),
        F.sum("bonus").alias("bonus"), F.sum("after_timeout").alias("timeout"),
        F.sum("start_credit").alias("steals")).orderBy("season_id")
    report = dict(batch=BATCH, team_games=forms.count(), accepted_games=targets.count(),
                  possessions=saved.count(), seasons=[r.asDict() for r in summary.collect()])
    spark.createDataFrame([(json.dumps(report),)], ["value"]).coalesce(1).write.text(root + "/verified")
    print(json.dumps(report))
    spark.stop()


if __name__ == "__main__":
    main()
