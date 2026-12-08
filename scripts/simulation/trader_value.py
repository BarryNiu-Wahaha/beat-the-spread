"""Transparent hindsight-assisted trader experiment and hypothetical accounting.

No cloud, Spark or application dependency. Judgment correctness is an imposed
input; economic outputs are settled against the actual game winner.
"""

import csv
from io import StringIO
from itertools import product
import json
import math
from pathlib import Path
import random
from statistics import mean, median


FEATURES = {"3pt": "fg3_attempts", "2pt": "fg2_attempts",
            "turnover": "turnovers", "ft": "offensive_ft_attempts"}
CONTROLS = (*FEATURES, "pace")
METRICS = ("brier", "margin_absolute_error", "total_absolute_error")


def default_config():
    """Load the frozen project protocol for local/offline use."""
    path = Path(__file__).resolve().parents[2] / "data/metadata/trader_validation_70.json"
    return json.loads(path.read_text(encoding="utf-8"))


def validate_config(config):
    """Reject unsupported changes to the agreed experimental unit."""
    ids = [row["game_id"] for row in config["games"]]
    if not ids or len(ids) != len(set(ids)):
        raise ValueError("Games must be nonempty and unique")
    required = {"decisions_per_game": 10, "active_home_possessions": 10}
    if (any(config.get(key) != number for key, number in required.items())
            or config.get("correct_decisions_per_game") not in (7, 8)):
        raise ValueError("Protocol requires ten decisions, ten possessions and seven/eight correct calls")
    for key in ("mask_repeats", "paths_per_forecast", "partitions"):
        if not isinstance(config[key], int) or isinstance(config[key], bool) or config[key] < 1:
            raise ValueError(f"{key} must be a positive integer")
    if not (1 < config["up_multiplier"] <= 3 or
            (config["up_multiplier"] == 1 and config.get("locked_holdout") is True)):
        raise ValueError("up_multiplier must be above one and no more than three")
    if not (0 <= config["theoretical_hold"] < config["probability_clip"] < .5):
        raise ValueError("Invalid hold or probability clipping")
    for key in ("handles_per_game", "batch_costs"):
        if not config[key] or any(not math.isfinite(x) or x <= 0 for x in config[key]):
            raise ValueError(f"{key} must contain positive finite amounts")
    for key in ("home_stake_fractions", "scenario_volume_retention"):
        if not config[key] or any(not math.isfinite(x) or not 0 < x <= 1 for x in config[key]):
            raise ValueError(f"{key} must contain fractions in (0, 1]")


def decision_states(game, replay, audit_count):
    """Validate an ordered complete replay and expose ten disjoint home windows."""
    if len(replay) != audit_count:
        raise ValueError("Replay count differs from audit")
    home, away = int(game["home_team_id"]), int(game["away_team_id"])
    scores = {home: 0, away: 0}
    states, home_indices, starts = [], [], set()
    previous_period, previous_start, previous_end = 0, -1, 0
    for index, row in enumerate(replay):
        period, event = int(row["period_no"]), int(row["start_event"])
        clock, duration = int(row["start_seconds_remaining"]), int(row["duration_seconds"])
        team, points = int(row["offense_team_id"]), int(row["offense_points"])
        start = (period, event)
        if (start in starts or period < previous_period
                or (period == previous_period and (event <= previous_start or clock > previous_end))
                or int(row["end_event"]) < event or team not in scores
                or period < 1 or clock < 0 or duration < 0 or duration > clock or points < 0
                or clock > (720 if period <= 4 else 300)):
            raise ValueError(f"Invalid replay boundary at index {index}")
        starts.add(start)
        states.append(dict(index=index, home_team_id=home, away_team_id=away,
                           home_score=scores[home], away_score=scores[away],
                           period=period, clock=clock, offense_team_id=team,
                           start_type=row["start_type"]))
        if team == home:
            home_indices.append(index)
        scores[team] += points
        previous_period, previous_start, previous_end = period, event, clock - duration
    if (scores[home], scores[away]) != (int(game["home_final"]), int(game["away_final"])):
        raise ValueError("Replay scores differ from final score")
    if scores[home] == scores[away]:
        raise ValueError("Completed NBA moneyline replay cannot end tied")
    if len(home_indices) < 100:
        raise ValueError("Need at least 100 home possessions for ten disjoint windows")
    decisions = []
    last_offset = -10
    for number in range(10):
        offset = number * (len(home_indices) - 10) // 9
        if offset < last_offset + 10:
            raise ValueError("Overlapping home possession windows")
        indices = home_indices[offset:offset + 10]
        window = [replay[index] for index in indices]
        observed = {feature: sum(row[column] > 0 for row in window) / 10
                    for feature, column in FEATURES.items()}
        observed["pace"] = mean(row["duration_seconds"] for row in window)
        decisions.append(dict(decision=number, feature=CONTROLS[number % 5],
                              replay_index=indices[0], state=states[indices[0]],
                              window_indices=indices, observed=observed))
        last_offset = offset
    return decisions


def judgment_direction(feature, observed, baseline):
    """Use hindsight for the direction only; pace up means shorter duration."""
    delta = baseline - observed if feature == "pace" else observed - baseline
    if not math.isfinite(delta) or abs(delta) < 1e-12:
        raise ValueError("Unlabelled/tied hindsight signal; do not count it as correct")
    return 1 if delta > 0 else -1


def correctness_masks(seed, repeats, correct=7):
    """Preserve old seven-call masks; eight-call masks repair one old error."""
    if correct not in (7, 8):
        raise ValueError("Only seven/eight correct decisions are supported")
    rng = random.Random(seed)
    masks = [sorted(rng.sample(range(10), 7)) for _ in range(repeats)]
    if correct == 8:
        upgrade = random.Random(f"{seed}:upgrade80")
        masks = [sorted(mask + [upgrade.choice([i for i in range(10) if i not in mask])])
                 for mask in masks]
    return masks


def scenario_side(direction, correct):
    return "up" if direction * (1 if correct else -1) > 0 else "down"


def evaluate_game(game, replay, audit_count, config, forecast, on_decision=None):
    """Run baseline/up/down once per start; label with the observed future window."""
    rows = []
    for decision in decision_states(game, replay, audit_count):
        feature = decision["feature"]
        seed = f"{config['seed']}:{game['game_id']}:{decision['decision']}"
        baseline = forecast(decision["state"], {}, seed)
        reference = (baseline["sampled_mean_duration"] if feature == "pace"
                     else baseline["sampled_rates"][feature])
        observed = decision["observed"][feature]
        direction = judgment_direction(feature, observed, reference)
        row = dict(game=game, **decision, reference=reference, direction=direction,
                   seed=seed, baseline=baseline,
                   up=forecast(decision["state"], {feature: config["up_multiplier"]}, seed),
                   down=forecast(decision["state"], {feature: 1 / config["up_multiplier"]}, seed))
        rows.append(row)
        if on_decision:
            on_decision(row)
    return rows


def forecast_metrics(summary, game):
    margin = int(game["home_final"]) - int(game["away_final"])
    total = int(game["home_final"]) + int(game["away_final"])
    return dict(brier=(summary["win_prob_home"] - int(margin > 0)) ** 2,
                margin_absolute_error=abs(summary["margin_mean"] - margin),
                total_absolute_error=abs(summary["total_mean"] - total))


def settle_market(probability, handle, home_share, home_won, hold=.045, clip=.05):
    """Settle only new moneyline bets; gross payouts include returned principal."""
    if (not all(math.isfinite(x) for x in (probability, handle, home_share, hold, clip))
            or not 0 <= probability <= 1 or handle < 0 or not 0 <= home_share <= 1
            or not 0 <= hold < 1 or not 0 < clip < .5):
        raise ValueError("Invalid probability, handle, stake split or pricing parameters")
    p = min(1 - clip, max(clip, probability))
    # With high-certainty favorites the proportional vig can imply odds <1.
    # Such prices are untradeable: fail instead of silently inventing payouts.
    home_odds, away_odds = (1 - hold) / p, (1 - hold) / (1 - p)
    if min(home_odds, away_odds) <= 1:
        raise ValueError("Clipping must exceed theoretical hold to keep decimal odds above one")
    home_stake, away_stake = handle * home_share, handle * (1 - home_share)
    payout = home_stake * home_odds if home_won else away_stake * away_odds
    return dict(home_odds=home_odds, away_odds=away_odds,
                home_stake=home_stake, away_stake=away_stake, handle=handle,
                payout=payout, profit=handle - payout,
                realized_hold=(handle - payout) / handle if handle else None,
                overround=1 / home_odds + 1 / away_odds - 1,
                probability_clipped=p != probability)


def _spread(values):
    return dict(mean=mean(values), median=median(values), minimum=min(values), maximum=max(values))


def build_report(config, evidence):
    """Score forecasts and paired ledgers, without assuming either probability is truth."""
    validate_config(config)
    grouped = {}
    for row in evidence:
        grouped.setdefault(row["game"]["game_id"], []).append(row)
    ids = [row["game_id"] for row in config["games"]]
    if set(grouped) != set(ids):
        raise ValueError("Evidence does not cover exactly the frozen games")
    for rows in grouped.values():
        rows.sort(key=lambda row: row["decision"])
        if [row["decision"] for row in rows] != list(range(10)):
            raise ValueError("Each game needs exactly ten unique decision forecasts")
    masks = {game_id: correctness_masks(f"{config['seed']}:{game_id}", config["mask_repeats"],
                                       config["correct_decisions_per_game"])
             for game_id in ids}
    predictions, choices = [], {}
    for game_id in ids:
        rows = grouped[game_id]
        game = rows[0]["game"]
        for repeat, mask in enumerate(masks[game_id]):
            selected = [row[scenario_side(row["direction"], row["decision"] in mask)] for row in rows]
            choices[game_id, repeat] = selected
            for side, forecasts in (("baseline", [row["baseline"] for row in rows]),
                                     ("scenario", selected)):
                errors = [forecast_metrics(forecast, game) for forecast in forecasts]
                predictions.append(dict(game_id=game_id, repeat=repeat, side=side,
                                        **{metric: mean(row[metric] for row in errors) for metric in METRICS}))
    ledgers, game_ledgers, economics = [], [], []
    for handle, share, retention, cost in product(
            config["handles_per_game"], config["home_stake_fractions"],
            config["scenario_volume_retention"], config["batch_costs"]):
        batch_rows = []
        for repeat in range(config["mask_repeats"]):
            totals = {f"{side}_{key}": 0.0 for side in ("baseline", "scenario")
                      for key in ("handle", "home_stake", "away_stake", "payout", "profit")}
            clipped = {"baseline": 0, "scenario": 0}
            for game_id in ids:
                rows = grouped[game_id]
                won = rows[0]["game"]["home_final"] > rows[0]["game"]["away_final"]
                game_totals = {key: 0.0 for key in totals}
                for index, row in enumerate(rows):
                    for side, forecast, volume in (
                            ("baseline", row["baseline"], handle / 10),
                            ("scenario", choices[game_id, repeat][index], handle / 10 * retention)):
                        settled = settle_market(forecast["win_prob_home"], volume, share, won,
                                                config["theoretical_hold"], config["probability_clip"])
                        for key in ("handle", "home_stake", "away_stake", "payout", "profit"):
                            totals[f"{side}_{key}"] += settled[key]
                            game_totals[f"{side}_{key}"] += settled[key]
                        clipped[side] += settled["probability_clipped"]
                if cost == config["batch_costs"][0]:
                    game_ledgers.append(dict(game_id=game_id, repeat=repeat, handle_per_game=handle,
                                             home_share=share, retention=retention, **game_totals,
                                             incremental_profit=game_totals["scenario_profit"] - game_totals["baseline_profit"]))
            delta = totals["scenario_profit"] - totals["baseline_profit"]
            ledger = dict(handle_per_game=handle, home_share=share, retention=retention,
                          cost=cost, repeat=repeat, **totals, incremental_profit=delta,
                          net_incremental_profit=delta - cost, roi=(delta - cost) / cost,
                          baseline_clipped_quotes=clipped["baseline"],
                          scenario_clipped_quotes=clipped["scenario"])
            for side in ("baseline", "scenario"):
                ledger[f"{side}_realized_hold"] = totals[f"{side}_profit"] / totals[f"{side}_handle"]
            ledgers.append(ledger)
            batch_rows.append(ledger)
        economics.append(dict(handle_per_game=handle, home_share=share, retention=retention,
                              batch_cost=cost, incremental_profit=_spread([r["incremental_profit"] for r in batch_rows]),
                              roi=_spread([r["roi"] for r in batch_rows])))
    changes = {}
    for metric in METRICS:
        deltas = []
        for repeat in range(config["mask_repeats"]):
            base = mean(r[metric] for r in predictions if r["repeat"] == repeat and r["side"] == "baseline")
            scenario = mean(r[metric] for r in predictions if r["repeat"] == repeat and r["side"] == "scenario")
            deltas.append(base - scenario)
        changes[metric] = _spread(deltas)
    return dict(experiment=config["experiment"], games=ids, measured_trader_skill=False,
                assumed_judgment_accuracy=config["correct_decisions_per_game"] / 10, correctness_masks=masks,
                paths_per_forecast=config["paths_per_forecast"],
                market_benchmark=config["market_benchmark"],
                overround=1 / (1 - config["theoretical_hold"]) - 1,
                forecast_improvement=changes, predictions=predictions,
                ledgers=ledgers, game_ledgers=game_ledgers, economics=economics,
                caveat="Hindsight-assisted five-game sensitivity case study. Mask ranges are not confidence intervals; costs, handle and customer response are hypothetical.")


def csv_text(rows):
    stream = StringIO(newline="")
    if rows:
        writer = csv.DictWriter(stream, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)
    return stream.getvalue()


def presentation_text(config, report):
    """Produce a readable report with assumptions adjacent to numerical results."""
    lines = ["# Five-game trader value sensitivity experiment", "",
             report["caveat"], "", f"**Assumed directional judgment accuracy: {report['assumed_judgment_accuracy']:.0%}; not measured human skill.**",
             f"Forecast budget: {report['paths_per_forecast']:,} paths per baseline/up/down forecast.",
             f"Market benchmark: {report['market_benchmark']}", "",
             "## Forecast scores", "",
             "Positive improvement means lower error versus the unchanged engine baseline.",
             "Games have equal weight. Within-game starts share the same final result.", "",
             "| Metric | Mean improvement | Minimum across masks | Maximum across masks |",
             "| --- | ---: | ---: | ---: |"]
    for metric, change in report["forecast_improvement"].items():
        lines.append(f"| {metric} | {change['mean']:.5f} | {change['minimum']:.5f} | {change['maximum']:.5f} |")
    lines += ["", "## Hypothetical economic sensitivity", "",
              "Moneyline including overtime. Quotes are generated from model probabilities, not actual DraftKings quotes.",
              "New bets only; handle is divided over ten starts/game. No existing bets are repriced.",
              f"{config['cost_basis']}. {config['customer_response']}.",
              "ROI = (incremental gross profit - batch cost) / batch cost. No annualization.",
              "Clipped extreme probabilities change prices; inspect clipped-quote counts in ledgers.csv.", "",
              "| Handle/game | Home stake share | Volume retained | Cost, five games | Mean incremental gross P&L | Gross P&L range | Mean ROI |",
              "| ---: | ---: | ---: | ---: | ---: | ---: | ---: |"]
    for row in report["economics"]:
        gain = row["incremental_profit"]
        lines.append(f"| ${row['handle_per_game']:,.0f} | {row['home_share']:.0%} | {row['retention']:.0%} | "
                     f"${row['batch_cost']:,.0f} | ${gain['mean']:,.2f} | "
                     f"${gain['minimum']:,.2f} to ${gain['maximum']:,.2f} | {row['roi']['mean']:.1%} |")
    lines += ["", "Break-even incremental cost equals incremental gross P&L when positive; negative gross P&L cannot recover a positive cost.",
              "These ranges vary where the judgment errors occur; they do not measure Monte Carlo error, real trader skill or population uncertainty.",
              "Future information is used only to construct the assumed trader directions. Historical model data are strictly pregame.",
              "No verified historical DraftKings closing spread/total is available in the current project; no market outperformance claim is made.", ""]
    return "\n".join(lines)
