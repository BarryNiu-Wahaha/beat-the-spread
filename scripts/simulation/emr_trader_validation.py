"""Finite Spark job: five-game hindsight-assisted trader value experiment.

Reads existing warehouse data and writes only a new validation run prefix.
This is separate from the persistent Game Desk monitor service.
"""

import argparse
from datetime import datetime, timezone
import json
import time
from urllib.parse import urlparse

try:
    from scripts.simulation import trader_value as value
    from scripts.simulation.emr_simulation_engine import CompactModel, run_paths, summarize
except ModuleNotFoundError:
    import trader_value as value
    from emr_simulation_engine import CompactModel, run_paths, summarize


def distributed_forecast(spark, payload, state, weights, seed, config):
    """One forecast, with matched path seeds across baseline/up/down variants."""
    team_id = state["home_team_id"]
    horizon = config["active_home_possessions"]

    def sample_partition(path_ids):
        # Construct from this game's payload, avoiding cross-game worker-cache identity.
        model = CompactModel(payload.value)
        return iter(run_paths(model, state, weights, team_id, seed, path_ids, horizon,
                              diagnostic_possessions=horizon))

    outcomes = spark.sparkContext.parallelize(
        range(config["paths_per_forecast"]), config["partitions"]).mapPartitions(sample_partition).collect()
    if len(outcomes) != config["paths_per_forecast"]:
        raise ValueError("Spark returned an incomplete forecast")
    return summarize(outcomes, spread=0)


def run_experiment(spark, config, output, save):
    """Save game-specific pregame models, checkpoint evidence and final reports."""
    from pyspark.sql import functions as F
    try:
        from scripts.simulation.build_emr_simulation_model import prepare_historical_rows, aggregate_pools
    except ModuleNotFoundError:
        from build_emr_simulation_model import prepare_historical_rows, aggregate_pools

    value.validate_config(config)
    source = config["warehouse"].rstrip("/")
    if output == source or output.startswith(source + "/"):
        raise ValueError("Validation output must not be inside the warehouse source")
    started = time.monotonic()
    games = spark.read.parquet(source + "/dim_game").cache()
    audits = spark.read.parquet(source + "/game_audit").cache()
    facts = spark.read.parquet(source + "/fact_possession")
    evidence, manifests = [], []
    try:
        for selected in config["games"]:
            game_id = selected["game_id"]
            game_rows = games.where(F.col("game_id") == game_id).collect()
            audit_rows = audits.where(F.col("game_id") == game_id).collect()
            if len(game_rows) != 1 or len(audit_rows) != 1:
                raise ValueError(f"Missing or duplicated game/audit: {game_id}")
            game, audit = game_rows[0].asDict(), audit_rows[0].asDict()
            game["game_date"] = str(game["game_date"])
            if game["game_date"][:10] != selected["date"] or audit["status"] != "accepted":
                raise ValueError(f"Frozen game date or accepted audit differs: {game_id}")
            replay = [row.asDict() for row in facts.where(
                (F.col("game_id") == game_id) & (F.col("season_id") == int(game["season_id"]))
                ).orderBy("period_no", "start_event").collect()]
            value.decision_states(game, replay, int(audit["possessions"]))
            save(f"progress/{game_id}-validated.json", dict(game=game, audit=audit))
            policy = config.get("recency_policy", "half_life")
            history = prepare_historical_rows(games, audits, facts, game_id, policy).cache()
            payload = None
            try:
                eligible = history.count()
                if not eligible:
                    raise ValueError(f"No pregame model data for {game_id}")
                latest = history.agg(F.max("source_date").alias("latest_date")).first().latest_date
                if str(latest) >= game["game_date"][:10]:
                    raise ValueError("Historical cutoff violation")
                model_path = output + f"/models/{game_id}/outcome_pool"
                aggregate_pools(history).write.mode("errorifexists").parquet(model_path)
                pool_rows = [row.asDict() for row in spark.read.parquet(model_path).collect()]
                manifest = dict(game_id=game_id, target_date=game["game_date"],
                                latest_training_date=str(latest), eligible_possessions=eligible,
                                pool_rows=len(pool_rows), source=source, model_path=model_path,
                                model_version="emr_conditional_v1", sample_cap=None,
                                baseline_precomputed=False,
                                recency_policy=policy,
                                weight_rule=("age tiers 1/.5/.25/.02, 1.5 per shared team"
                                             if policy == "recent_tiers" else
                                             "3-year recency half-life, 0.1 floor, 1.5 per shared team"))
                manifests.append(manifest)
                save(f"models/{game_id}/manifest.json", manifest)
                payload = spark.sparkContext.broadcast(pool_rows)

                def forecast(state, weights, seed):
                    forecast_started = time.monotonic()
                    result = distributed_forecast(spark, payload, state, weights, seed, config)
                    result["compute_seconds"] = time.monotonic() - forecast_started
                    return result

                def on_decision(row):
                    name = f"evidence/{game_id}/{row['decision']:02d}.json"
                    save(name, row)
                    print(json.dumps(dict(game_id=game_id, decision=row["decision"],
                                          status="checkpoint_saved")), flush=True)

                if config.get("retrieval") == "knn_state_v1":
                    try:
                        from scripts.simulation.emr_trader_strength import distributed_variants
                        from scripts.simulation.trader_strength import joint_weights
                    except ModuleNotFoundError:
                        from emr_trader_strength import distributed_variants
                        from trader_strength import joint_weights
                    for decision in value.decision_states(game, replay, int(audit["possessions"])):
                        seed = f"{config['seed']}:{game_id}:{decision['decision']}"
                        ref = forecast(decision["state"], {}, seed)
                        directions, variants = joint_weights({**decision, "baseline":ref},
                                                             config["up_multiplier"])
                        variants["baseline"] = {}
                        results = distributed_variants(spark, payload, decision["state"], variants, seed, config)
                        row = dict(**decision, **results, game=game, seed=seed, directions=directions,
                                   direction=1, joint_weights=variants, reference=ref)
                        row["feature"] = "all_five"
                        evidence.append(row)
                        on_decision(row)
                else:
                    evidence.extend(value.evaluate_game(game, replay, int(audit["possessions"]),
                                                        config, forecast, on_decision))
            finally:
                history.unpersist()
                if payload is not None:
                    payload.destroy()
        report = value.build_report(config, evidence)
        report["model_manifests"] = manifests
        report["elapsed_seconds"] = time.monotonic() - started
        report["completed_at"] = datetime.now(timezone.utc).isoformat()
        save("evidence.json", evidence)
        save("summary.json", report)
        save("predictions.csv", value.csv_text(report["predictions"]))
        save("ledgers.csv", value.csv_text(report["ledgers"]))
        save("game-ledgers.csv", value.csv_text(report["game_ledgers"]))
        save("report.md", value.presentation_text(config, report))
        save("_SUCCESS.json", dict(experiment=config["experiment"], games=len(config["games"]),
                                   decisions=len(evidence), elapsed_seconds=report["elapsed_seconds"]))
        return report
    finally:
        games.unpersist()
        audits.unpersist()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", required=True, help="Immutable S3 config URI")
    parser.add_argument("--output", required=True, help="New validation run prefix")
    args = parser.parse_args()
    import boto3
    from pyspark.sql import SparkSession

    s3 = boto3.client("s3", region_name="us-east-1")
    config_uri = urlparse(args.config)
    output = urlparse(args.output)
    expected = "/nba-sim/simulation/validation/trader70/"
    if (config_uri.scheme != "s3" or output.scheme != "s3"
            or output.netloc != "draftkings-datalake" or not output.path.startswith(expected)
            or len(output.path[len(expected):].strip("/")) == 0):
        raise ValueError("Expected config URI and a new project validation output prefix")
    config = json.loads(s3.get_object(Bucket=config_uri.netloc, Key=config_uri.path.lstrip("/"))["Body"].read())
    value.validate_config(config)

    def save(name, data):
        content = data if isinstance(data, str) else json.dumps(data, indent=2, default=str, allow_nan=False)
        content_type = ("application/json" if name.endswith(".json") else
                        "text/csv" if name.endswith(".csv") else "text/markdown")
        s3.put_object(Bucket=output.netloc, Key=output.path.strip("/") + "/" + name,
                      Body=content.encode("utf-8"), ContentType=content_type, IfNoneMatch="*")

    spark = SparkSession.builder.appName("Trader70 five-game sensitivity experiment").getOrCreate()
    try:
        run_experiment(spark, config, args.output.rstrip("/"), save)
    except Exception as error:
        save("_FAILED.json", dict(error=str(error), type=type(error).__name__))
        raise
    finally:
        spark.stop()


if __name__ == "__main__":
    main()
