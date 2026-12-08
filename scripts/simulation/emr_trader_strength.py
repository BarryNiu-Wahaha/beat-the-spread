"""Finite stronger-weight sweep reusing completed model pools and forecasts."""

import argparse
from collections import defaultdict
from datetime import datetime, timezone
import json
import time
from urllib.parse import urlparse

try:
    from scripts.simulation import trader_value as value, trader_strength as strength
    from scripts.simulation.emr_simulation_engine import CompactModel, run_paths, summarize
except ModuleNotFoundError:
    import trader_value as value
    import trader_strength as strength
    from emr_simulation_engine import CompactModel, run_paths, summarize


def distributed_variants(spark, payload, state, variants, seed, config):
    """Share model construction across all six new variants in each partition."""
    paths, horizon = config["paths_per_forecast"], config["active_home_possessions"]
    tasks = [(name, path_id) for name in variants for path_id in range(paths)]

    def sample_partition(items):
        if config.get("retrieval") == "knn_state_v1":
            try:
                from scripts.simulation.knn_state_model import KnnStateModel
            except ModuleNotFoundError:
                from knn_state_model import KnnStateModel
            model = KnnStateModel(payload.value, config.get("neighbor_count", 3),
                                  config.get("standardize", False))
        else:
            model = CompactModel(payload.value)
        grouped = defaultdict(list)
        for name, path_id in items:
            grouped[name].append(path_id)
        for name, ids in grouped.items():
            for outcome in run_paths(model, state, variants[name], state["home_team_id"], seed,
                                     ids, horizon, diagnostic_possessions=horizon):
                yield name, outcome

    outcomes = spark.sparkContext.parallelize(tasks, config["partitions"]).mapPartitions(sample_partition).collect()
    grouped = defaultdict(list)
    for name, outcome in outcomes:
        grouped[name].append(outcome)
    if set(grouped) != set(variants) or any(len(rows) != paths for rows in grouped.values()):
        raise ValueError("Incomplete or unexpected stronger-weight path results")
    return {name: summarize(rows, spread=0) for name, rows in grouped.items()}


def run_experiment(spark, config, save, load):
    """Read only existing model Parquet and evidence; never rebuild history."""
    started = time.monotonic()
    strength.validate_sweep(config)
    source = config["reuse_run"].rstrip("/")
    original_config = load(config["reuse_config_uri"])
    old_summary, old_evidence, success = (load(source + "/" + name)
                                         for name in ("summary.json", "evidence.json", "_SUCCESS.json"))
    strength.validate_source(config, original_config, old_evidence, old_summary, success)
    by_strength = {1.2: old_evidence, **{x: [] for x in config.get("strength_multipliers", [])}}
    joint = config.get("adjustment_mode") == "all_five"
    joint_rows = []
    grid = config.get("validation_weights", [])
    grid_rows = {w: [] for w in grid}
    fresh_base = config.get("standardize", False) and bool(grid)
    if grid and not fresh_base:
        knn_source = config["knn_reference_run"]
        prior = load(knn_source + "/evidence.json")
        if load(knn_source + "/_SUCCESS.json")["decisions"] != len(old_evidence):
            raise ValueError("Incomplete KNN baseline")
        knn_baselines = {(r["game"]["game_id"], r["decision"]): r for r in prior}
    manifests = {m["game_id"]: m for m in old_summary["model_manifests"]}
    for game in config["games"]:
        game_id = game["game_id"]
        manifest = manifests[game_id]
        pool_rows = [row.asDict() for row in spark.read.parquet(manifest["model_path"]).collect()]
        if len(pool_rows) != manifest["pool_rows"]:
            raise ValueError("Saved model row count differs from its manifest")
        payload = spark.sparkContext.broadcast(pool_rows)
        save(f"models/{game_id}/manifest.json", {**manifest, "reused": True})
        rows = [row for row in old_evidence if row["game"]["game_id"] == game_id]
        try:
            def forecast(state, variants, seed):
                return distributed_variants(spark, payload, state, variants, seed, config)

            if joint:
                for row in rows:
                    if grid:
                        prior = row if fresh_base else knn_baselines[game_id, row["decision"]]
                        if prior["seed"] != row["seed"] or prior["state"] != row["state"]:
                            raise ValueError("KNN reference start differs")
                        variants = {}
                        for w in grid:
                            directions, pair = strength.joint_weights(row, w)
                            if not fresh_base and directions != prior["directions"]:
                                raise ValueError("Trader directions differ")
                            for side in pair:
                                variants[f"{w}:{side}"] = pair[side]
                        if fresh_base:
                            variants["baseline"] = {}
                        results = forecast(row["state"], variants, row["seed"])
                        for w in grid:
                            grid_rows[w].append({**prior, "direction":1, "directions":directions,
                                                 "feature":"all_five",
                                                 "baseline":results.get("baseline",prior["baseline"]),
                                                 "up":results[f"{w}:up"],
                                                 "down":results[f"{w}:down"],
                                                 "joint_weights":strength.joint_weights(row,w)[1]})
                        save(f"progress/{game_id}/{row['decision']:02d}.json", dict(seed=row["seed"]))
                        continue
                    directions, variants = strength.joint_weights(row, config["up_multiplier"])
                    if config.get("retrieval") == "knn_state_v1":
                        variants["baseline"] = {}
                    results = forecast(row["state"], variants, row["seed"])
                    updated = {**row, **results, "direction": 1, "feature": "all_five",
                               "directions": directions, "joint_weights": variants,
                               "reference": {**row["baseline"]["sampled_rates"],
                                             "pace": row["baseline"]["sampled_mean_duration"]}}
                    joint_rows.append(updated)
                    save(f"evidence/{game_id}/{row['decision']:02d}.json", updated)
                continue

            def on_decision(original, completed):
                for multiplier, row in completed.items():
                    save(f"evidence/weight-{multiplier:.1f}/{game_id}/{row['decision']:02d}.json", row)
                save(f"progress/{game_id}/{original['decision']:02d}.json",
                     dict(game_id=game_id, decision=original["decision"],
                          strengths=config["strength_multipliers"], baseline_reused=True))
                print(json.dumps(dict(game_id=game_id, decision=original["decision"],
                                      status="stronger_variants_saved")), flush=True)

            computed = strength.reforecast(rows, config, forecast, on_decision)
            for multiplier, evidence in computed.items():
                by_strength[multiplier].extend(evidence)
        finally:
            payload.destroy()
    if grid:
        for w, records in grid_rows.items():
            group = {**config, "up_multiplier": w}
            metrics = value.build_report(group, records)
            save(f"weight-{w}/summary.json", metrics)
            save(f"weight-{w}/evidence.json", records)
        save("_SUCCESS.json", dict(games=len(manifests), decisions=len(old_evidence),
                                   new_paths=(len(grid)*2+int(fresh_base))*len(old_evidence)*config["paths_per_forecast"]))
        return
    if joint:
        report = value.build_report(config, joint_rows)
        report.update(reused_source=source, skill_assumption=config["skill_assumption"])
        save("evidence.json", joint_rows)
        save("summary.json", report)
        save("report.md", config["skill_assumption"] + "\n\n" + value.presentation_text(config, report))
        for artifact in ("predictions", "ledgers", "game_ledgers"):
            save(artifact + ".csv", value.csv_text(report[artifact]))
        save("_SUCCESS.json", dict(games=len(manifests), decisions=len(joint_rows),
                                   new_forecasts=len(variants) * len(joint_rows),
                                   new_paths=len(variants) * len(joint_rows) * config["paths_per_forecast"]))
        return report
    reports, comparison = strength.strength_reports(config, by_strength)
    for name, (report_config, report) in reports.items():
        report["reused_source"] = source
        report["up_multiplier"] = report_config["up_multiplier"]
        save(name + "/summary.json", report)
        save(name + "/report.md", value.presentation_text(report_config, report))
        for artifact in ("predictions", "ledgers", "game_ledgers"):
            save(name + "/" + artifact + ".csv", value.csv_text(report[artifact]))
    summary = dict(comparison=comparison, baseline_scores={
        metric: sum(row[metric] for row in old_summary["predictions"] if row["side"] == "baseline")
        / sum(row["side"] == "baseline" for row in old_summary["predictions"])
        for metric in value.METRICS}, source=source, models_rebuilt=False,
        baseline_forecasts_recomputed=False, old_1_2_forecasts_recomputed=False,
        new_forecasts=len(old_evidence) * len(config["strength_multipliers"]) * 2,
        elapsed_seconds=time.monotonic() - started,
        completed_at=datetime.now(timezone.utc).isoformat())
    save("evidence.json", {str(multiplier): rows for multiplier, rows in by_strength.items()})
    save("comparison.csv", value.csv_text(comparison))
    save("summary.json", summary)
    lines = ["# Stronger trader weights: five-game sensitivity comparison", "",
             "Same five previously examined games, ten decision starts per game. Baseline and 1.2 forecasts reused.",
             "70% and 80% are imposed hindsight-assisted judgment accuracies, not measured human skill.",
             "Scores average games equally. Twenty error-placement arrangements are sensitivity scenarios, not confidence intervals.",
             "Money figures assume $100,000/game, 50:50 stakes, unchanged volume and $250 incremental cost for all five games.",
             "Quotes and wagers are hypothetical; actual DraftKings closing/live odds are unavailable.", "",
             "| Weight | Assumed accuracy | Brier | Margin MAE | Total MAE | Mean incremental gross P&L | Mean ROI |",
             "| ---: | ---: | ---: | ---: | ---: | ---: | ---: |"]
    for row in comparison:
        lines.append(f"| {row['weight']:.1f} | {row['assumed_accuracy']:.0%} | {row['brier']:.5f} | "
                     f"{row['margin_absolute_error']:.3f} | {row['total_absolute_error']:.3f} | "
                     f"${row.get('incremental_gross_profit', float('nan')):,.2f} | {row.get('roi', float('nan')):.1%} |")
    save("report.md", "\n".join(lines) + "\n")
    save("_SUCCESS.json", dict(games=len(config["games"]), decisions=len(old_evidence),
                               new_forecasts=summary["new_forecasts"],
                               new_paths=summary["new_forecasts"] * config["paths_per_forecast"]))
    return summary


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", required=True)
    parser.add_argument("--output", required=True)
    args = parser.parse_args()
    import boto3
    from pyspark.sql import SparkSession
    s3 = boto3.client("s3", region_name="us-east-1")
    root = "s3://draftkings-datalake/nba-sim/simulation/validation/trader70/"
    if not args.output.startswith(root) or args.output.rstrip("/") == root.rstrip("/"):
        raise ValueError("Expected a new project validation output prefix")

    def load(uri):
        parsed = urlparse(uri)
        if parsed.scheme != "s3":
            raise ValueError("Expected an S3 JSON artifact")
        return json.loads(s3.get_object(Bucket=parsed.netloc, Key=parsed.path.lstrip("/"))["Body"].read())

    target = urlparse(args.output)
    def save(name, data):
        body = data if isinstance(data, str) else json.dumps(data, indent=2, default=str, allow_nan=False)
        content_type = "application/json" if name.endswith(".json") else "text/plain"
        s3.put_object(Bucket=target.netloc, Key=target.path.strip("/") + "/" + name,
                      Body=body.encode("utf-8"), ContentType=content_type, IfNoneMatch="*")

    config = load(args.config)
    if args.output.rstrip("/") == config["reuse_run"].rstrip("/"):
        raise ValueError("Source and output must differ")
    spark = SparkSession.builder.appName("Trader stronger-weight reuse comparison").getOrCreate()
    try:
        run_experiment(spark, config, save, load)
    except Exception as error:
        save("_FAILED.json", dict(error=str(error), type=type(error).__name__))
        raise
    finally:
        spark.stop()


if __name__ == "__main__":
    main()
