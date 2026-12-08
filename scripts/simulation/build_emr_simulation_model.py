"""Build a complete weighted possession model from the existing S3 warehouse.

Run on EMR with spark-submit. This job prepares sampling data only; it does
not precompute a prediction for any replay possession.
"""

import argparse
import json

from pyspark.sql import SparkSession, functions as F


WAREHOUSE = "s3://draftkings-datalake/nba-sim/warehouse/regular-season/regular-20261129-mx2nzjyg"
MODEL_VERSION = "emr_conditional_v1"
GROUP_COLUMNS = ("group_type", "team_id", "period_key", "time_bin",
                 "margin_bin", "start_type")
OUTCOME_COLUMNS = ("offense_points", "duration_seconds", "fg2_attempts",
                   "fg3_attempts", "offensive_ft_attempts", "turnovers", "end_type")


def prepare_historical_rows(games, audits, facts, target_game_id, recency_policy="half_life"):
    """Keep every valid accepted/partial possession before the replay date."""
    targets = (games.where(F.col("game_id") == target_game_id)
               .select("game_date", "home_team_id", "away_team_id").collect())
    if len(targets) != 1:
        raise ValueError("Target game must occur exactly once in dim_game")
    target = targets[0]
    sources = games.select(
        "game_id", F.to_date("game_date").alias("source_date"),
        F.col("home_team_id").cast("long").alias("source_home"),
        F.col("away_team_id").cast("long").alias("source_away"))
    statuses = audits.select("game_id", F.col("status").alias("audit_status"))
    rows = (facts.join(sources, "game_id").join(statuses, "game_id")
            .where(F.col("audit_status").isin("accepted", "partial"))
            .where(F.col("source_date") < F.lit(target.game_date))
            .where((F.col("end_event") >= F.col("start_event"))
                   & (F.col("start_seconds_remaining") >= 0)
                   & (F.col("duration_seconds") >= 0)
                   & (F.col("duration_seconds") <= F.col("start_seconds_remaining"))
                   & (F.col("offense_points") >= 0)
                   & (F.col("offense_team_id").isin(F.col("source_home"), F.col("source_away")))
                   & (F.col("end_type") != "period_end")))
    days = F.datediff(F.lit(target.game_date), F.col("source_date"))
    recency = F.greatest(F.lit(0.1), F.pow(F.lit(2.0), -days / F.lit(365.25 * 3)))
    if recency_policy == "recent_tiers":
        recency = (F.when(days < 365.25, 1.0).when(days < 730.5, 0.5)
                   .when(days < 1095.75, 0.25).otherwise(0.02))
    elif recency_policy != "half_life":
        raise ValueError(f"Unknown recency policy: {recency_policy}")
    shared = (F.when((F.col("source_home") == target.home_team_id)
                     | (F.col("source_away") == target.home_team_id), 1).otherwise(0)
              + F.when((F.col("source_home") == target.away_team_id)
                       | (F.col("source_away") == target.away_team_id), 1).otherwise(0))
    return rows.withColumn("base_weight", recency * F.pow(F.lit(1.5), shared))


def aggregate_pools(rows):
    """Compress identical paired outcomes at each conditional fallback level."""
    prepared = (rows.withColumn("period_key", F.least(F.col("period_no"), F.lit(5)))
                .withColumn("time_bin", F.floor(F.col("start_seconds_remaining") / 180))
                .withColumn("margin_bin",
                            F.when(F.col("start_margin_offense") <= -10, -2)
                            .when(F.col("start_margin_offense") <= -3, -1)
                            .when(F.col("start_margin_offense") < 3, 0)
                            .when(F.col("start_margin_offense") < 10, 1).otherwise(2)))
    empty_long = F.lit(None).cast("long")
    empty_int = F.lit(None).cast("int")
    empty_string = F.lit(None).cast("string")
    levels = (
        ("team", F.col("offense_team_id"), F.col("period_key"),
         F.col("time_bin"), F.col("margin_bin"), F.col("start_type")),
        ("state", empty_long, F.col("period_key"),
         F.col("time_bin"), F.col("margin_bin"), F.col("start_type")),
        ("time", empty_long, F.col("period_key"),
         F.col("time_bin"), empty_int, F.col("start_type")),
        ("start", empty_long, F.col("period_key"),
         empty_int, empty_int, F.col("start_type")),
        ("period", empty_long, F.col("period_key"),
         empty_int, empty_int, empty_string),
        ("all", empty_long, empty_int, empty_int, empty_int, empty_string),
    )
    frames = [prepared.select(
        F.lit(name).alias("group_type"), team.alias("team_id"), period.alias("period_key"),
        time.alias("time_bin"), margin.alias("margin_bin"), start.alias("start_type"),
        *OUTCOME_COLUMNS, "base_weight")
        for name, team, period, time, margin, start in levels]
    expanded = frames[0]
    for frame in frames[1:]:
        expanded = expanded.unionByName(frame)
    return (expanded.groupBy(*GROUP_COLUMNS, *OUTCOME_COLUMNS)
            .agg(F.count("*").alias("sample_count"),
                 F.sum("base_weight").alias("base_mass"),
                 F.sum(F.col("base_weight") * F.col("base_weight")).alias("base_mass_sq")))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--warehouse", default=WAREHOUSE)
    parser.add_argument("--game-id", required=True)
    parser.add_argument("--output", required=True, help="New versioned S3 prefix; never the warehouse source")
    args = parser.parse_args()
    source = args.warehouse.rstrip("/")
    output = args.output.rstrip("/")
    if output.startswith(source + "/") or output == source:
        raise ValueError("Model output must not be inside the source warehouse batch")
    spark = SparkSession.builder.appName("NBA complete historical simulation model").getOrCreate()
    games = spark.read.parquet(source + "/dim_game")
    audits = spark.read.parquet(source + "/game_audit")
    facts = spark.read.parquet(source + "/fact_possession")
    rows = prepare_historical_rows(games, audits, facts, args.game_id).cache()
    eligible = rows.count()
    if eligible == 0:
        raise ValueError("No valid pregame possessions for model")
    status_counts = {row["audit_status"]: row["count"] for row in
                     rows.groupBy("audit_status").count().collect()}
    pools = aggregate_pools(rows)
    pools.write.mode("errorifexists").parquet(output + "/outcome_pool")
    pool_count = spark.read.parquet(output + "/outcome_pool").count()
    report = dict(model_version=MODEL_VERSION, game_id=args.game_id, source=source,
                  eligible_possessions=eligible, outcome_pool_rows=pool_count,
                  eligible_by_audit_status=status_counts,
                  included_audit_statuses=["accepted", "partial"],
                  sample_cap=None, baseline_precomputed=False,
                  game_weight_rule="3-year recency half-life, 0.1 floor, 1.5 per shared team")
    spark.createDataFrame([(json.dumps(report),)], ["value"]).coalesce(1).write.mode(
        "errorifexists").text(output + "/manifest")
    rows.unpersist()
    print(json.dumps(report, indent=2))
    spark.stop()


if __name__ == "__main__":
    main()
