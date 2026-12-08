"""Pure helpers for stronger-weight forecasts reusing the frozen first run."""

from collections import defaultdict
import math
from statistics import mean

try:
    from scripts.simulation import trader_value as value
except ModuleNotFoundError:
    import trader_value as value


def validate_sweep(config):
    value.validate_config(config)
    strengths = config.get("strength_multipliers", [])
    joint = config.get("adjustment_mode") == "all_five"
    if not joint and (not strengths or len(strengths) != len(set(strengths))
            or any(not math.isfinite(x) or x <= 1.2 or x > 3 for x in strengths)):
        raise ValueError("New strengths must be unique finite numbers above 1.2 and at most three")
    if not joint and config.get("skill_counts") != [7, 8]:
        raise ValueError("Report the paired 70% and 80% assumptions")
    root = "s3://draftkings-datalake/nba-sim/simulation/validation/trader70/"
    if not config.get("reuse_run", "").startswith(root):
        raise ValueError("Expected a completed project validation source run")
    if not config.get("reuse_config_uri", "").startswith(config["reuse_run"].rstrip("/") + "/"):
        raise ValueError("Original config must be inside the source run")


def validate_source(config, original_config, evidence, summary, success):
    """Reject partial evidence or changed settings before touching Spark models."""
    validate_sweep(config)
    if config.get("adjustment_mode") == "all_five" and any(
            config[k] != original_config[k] for k in
            ("recency_policy", "correct_decisions_per_game")):
        raise ValueError("Joint and single-control protocols differ")
    keys = ("games", "seed", "paths_per_forecast", "active_home_possessions", "decisions_per_game",
            "warehouse", "mask_repeats", "theoretical_hold", "probability_clip", "handles_per_game",
            "home_stake_fractions", "scenario_volume_retention", "batch_costs")
    if any(config[key] != original_config[key] for key in keys):
        raise ValueError("Source baseline configuration differs from this experiment")
    ids = [g["game_id"] for g in config["games"]]
    if success.get("games") != len(ids) or success.get("decisions") != len(ids) * 10:
        raise ValueError("Source run is not complete")
    grouped = defaultdict(list)
    for row in evidence:
        grouped[row["game"]["game_id"]].append(row)
    if set(grouped) != set(ids):
        raise ValueError("Source game IDs differ")
    for game in config["games"]:
        game_id = game["game_id"]
        rows = grouped[game_id]
        if sorted(r["decision"] for r in rows) != list(range(10)):
            raise ValueError("Source evidence must have ten unique starts per game")
        for row in rows:
            if (row["game"]["game_date"][:10] != game["date"]
                    or row["seed"] != f"{config['seed']}:{game_id}:{row['decision']}"
                    or row["direction"] not in (-1, 1)
                    or any(row[side]["runs"] != config["paths_per_forecast"] for side in ("baseline", "up", "down"))):
                raise ValueError("Source dates, seeds or path counts differ")
    manifests = summary.get("model_manifests", [])
    if sorted(m["game_id"] for m in manifests) != sorted(ids):
        raise ValueError("Source model manifests must match all games uniquely")
    for manifest in manifests:
        date = next(g["date"] for g in config["games"] if g["game_id"] == manifest["game_id"])
        expected = config["reuse_run"].rstrip("/") + f"/models/{manifest['game_id']}/outcome_pool"
        if (manifest["model_path"] != expected or manifest["target_date"][:10] != date
                or manifest["latest_training_date"] >= date):
            raise ValueError("Source model path or pregame cutoff mismatch")


def joint_weights(row, multiplier):
    baseline = row["baseline"]
    references = {**baseline["sampled_rates"], "pace": baseline["sampled_mean_duration"]}
    directions = {}
    for name in value.CONTROLS:
        observed, reference = row["observed"][name], references[name]
        directions[name] = (0 if abs(observed - reference) < 1e-12
                            else value.judgment_direction(name, observed, reference))
    variants = {side: {name: multiplier ** (sign * direction)
                       for name, direction in directions.items()}
                for side, sign in (("up", 1), ("down", -1))}
    return directions, variants


def reforecast(rows, config, forecast, on_decision=None):
    """Request only new up/down variants; retain baseline, labels and seeds."""
    output = {multiplier: [] for multiplier in config["strength_multipliers"]}
    for row in sorted(rows, key=lambda r: r["decision"]):
        feature = row["feature"]
        variants = {}
        for multiplier in output:
            variants[f"{multiplier}:up"] = {feature: multiplier}
            variants[f"{multiplier}:down"] = {feature: 1 / multiplier}
        forecasts = forecast(row["state"], variants, row["seed"])
        if set(forecasts) != set(variants):
            raise ValueError("Missing/extra stronger-weight forecasts")
        completed = {}
        for multiplier in output:
            updated = {**row, "up": forecasts[f"{multiplier}:up"],
                       "down": forecasts[f"{multiplier}:down"]}
            output[multiplier].append(updated)
            completed[multiplier] = updated
        if on_decision:
            on_decision(row, completed)
    return output


def strength_reports(config, evidence_by_strength):
    """Same error-placement masks, ledger rules and costs for every strength."""
    reports, comparison = {}, []
    for multiplier, evidence in sorted(evidence_by_strength.items()):
        for correct in config["skill_counts"]:
            report_config = {**config, "up_multiplier": multiplier, "correct_decisions_per_game": correct}
            report = value.build_report(report_config, evidence)
            key = f"weight-{multiplier:.1f}/accuracy-{correct * 10}"
            reports[key] = (report_config, report)
            scores = {metric: mean(r[metric] for r in report["predictions"] if r["side"] == "scenario")
                      for metric in value.METRICS}
            primary = [r for r in report["ledgers"] if r["handle_per_game"] == 100000
                       and r["home_share"] == .5 and r["retention"] == 1 and r["cost"] == 250]
            row = dict(weight=multiplier, assumed_accuracy=correct / 10, **scores)
            if primary:
                row.update(incremental_gross_profit=mean(r["incremental_profit"] for r in primary),
                           minimum_gross_profit=min(r["incremental_profit"] for r in primary),
                           maximum_gross_profit=max(r["incremental_profit"] for r in primary),
                           net_incremental_profit=mean(r["net_incremental_profit"] for r in primary),
                           roi=mean(r["roi"] for r in primary))
            comparison.append(row)
    return reports, comparison
