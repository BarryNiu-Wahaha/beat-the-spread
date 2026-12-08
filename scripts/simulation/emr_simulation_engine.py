"""Compact weighted empirical model and independent full-game path sampling.

This module has no Spark dependency. EMR executors can receive the same model
and run disjoint path ID batches with results stable across partition counts.
"""

from bisect import bisect_right
from collections import Counter, defaultdict
import math
import random

FEATURES = {"3pt": "fg3_attempts", "2pt": "fg2_attempts",
            "turnover": "turnovers", "ft": "offensive_ft_attempts"}
_WORKER_MODEL = None
_WORKER_ROWS_ID = None


def _margin_bin(margin):
    if margin <= -10:
        return -2
    if margin <= -3:
        return -1
    if margin < 3:
        return 0
    if margin < 10:
        return 1
    return 2


def _keys(team, period, clock, margin, start_type):
    period = min(int(period), 5)
    time_bin = max(0, int(clock)) // 180
    margin_bin = _margin_bin(margin)
    return (("team", team, period, time_bin, margin_bin, start_type),
            ("state", period, time_bin, margin_bin, start_type),
            ("time", period, time_bin, start_type),
            ("start", period, start_type), ("period", period), ("all",))


def _quantile(values, fraction):
    ordered = sorted(values)
    return ordered[round((len(ordered) - 1) * fraction)]


def _row_key(row):
    kind = row["group_type"]
    fields = {
        "team": ("team_id", "period_key", "time_bin", "margin_bin", "start_type"),
        "state": ("period_key", "time_bin", "margin_bin", "start_type"),
        "time": ("period_key", "time_bin", "start_type"),
        "start": ("period_key", "start_type"),
        "period": ("period_key",),
        "all": (),
    }
    return (kind, *(row[name] for name in fields[kind]))


class CompactModel:
    """Read aggregated outcome rows without restoring individual possessions."""

    def __init__(self, rows):
        self.groups = defaultdict(list)
        group_masses = defaultdict(lambda: [0.0, 0.0])
        for row in rows:
            row = dict(row)
            if (row["sample_count"] <= 0 or row["base_mass"] <= 0
                    or row["base_mass_sq"] <= 0):
                raise ValueError("Historical outcome mass must be positive")
            key = _row_key(row)
            self.groups[key].append(row)
            group_masses[key][0] += row["base_mass"]
            group_masses[key][1] += row["base_mass_sq"]
        if not self.groups.get(("all",)):
            raise ValueError("Model requires a broad historical fallback pool")
        self.baseline_ess = {key: mass * mass / squared
                             for key, (mass, squared) in group_masses.items()}
        self.cache = {}

    def candidates(self, team, period, clock, margin, start_type):
        keys = _keys(team, period, clock, margin, start_type)
        for key in keys[:-1]:
            if self.baseline_ess.get(key, 0) >= 30:
                return key, self.groups[key]
        return keys[-1], self.groups[keys[-1]]

    def draw(self, rng, key, pool, weights):
        cache_key = (key, tuple(sorted(weights.items())))
        if cache_key not in self.cache:
            cumulative = []
            total = squared = 0.0
            for row in pool:
                factor = 1.0
                for name, column in FEATURES.items():
                    if row[column] > 0:
                        factor *= weights.get(name, 1.0)
                duration = row["duration_seconds"]
                factor *= weights.get("pace", 1.0) ** max(-3, min(3, (12 - duration) / 12))
                total += row["base_mass"] * factor
                squared += row["base_mass_sq"] * factor * factor
                cumulative.append(total)
            if total <= 0 or squared <= 0:
                raise ValueError("Scenario has no positive historical mass")
            self.cache[cache_key] = cumulative, total, total * total / squared
        cumulative, total, effective_size = self.cache[cache_key]
        choice = bisect_right(cumulative, rng.random() * total)
        return pool[min(choice, len(pool) - 1)], effective_size


def _model_for_broadcast(rows):
    """Reuse the indexed model in a persistent Spark Python worker."""
    global _WORKER_MODEL, _WORKER_ROWS_ID
    if _WORKER_MODEL is None or _WORKER_ROWS_ID != id(rows):
        _WORKER_MODEL = CompactModel(rows)
        _WORKER_ROWS_ID = id(rows)
    return _WORKER_MODEL


def _validate(weights, state, team_id):
    if team_id not in (int(state["home_team_id"]), int(state["away_team_id"])):
        raise ValueError("Adjusted team must be in the game")
    if set(weights) - (set(FEATURES) | {"pace"}):
        raise ValueError("Unknown Trader control")
    if any(not math.isfinite(value) or value < 0 or value > 3
           for value in weights.values()) or weights.get("pace", 1) == 0:
        raise ValueError("Trader weights must be within 0–3, with positive pace")


def run_paths(model, state, weights, team_id, seed, path_ids,
              active_possessions=None, diagnostic_possessions=None):
    """Generate one complete remaining-game outcome per path ID."""
    _validate(weights, state, team_id)
    team_id = int(team_id)
    if active_possessions is not None and active_possessions < 0:
        raise ValueError("active_possessions cannot be negative")
    if diagnostic_possessions is not None and diagnostic_possessions < 0:
        raise ValueError("diagnostic_possessions cannot be negative")
    home, away = int(state["home_team_id"]), int(state["away_team_id"])
    outcomes = []
    for path_id in path_ids:
        rng = random.Random(f"{seed}:{path_id}")
        score = {home: int(state["home_score"]), away: int(state["away_score"])}
        period, clock = int(state["period"]), int(state["clock"])
        offense, start_type = int(state["offense_team_id"]), state["start_type"]
        steps = zeros = target_starts = broad = 0
        minimum_ess = float("inf")
        sampled_target = sampled_duration = 0
        sampled_features = Counter()
        while steps < 1200:
            if clock <= 0:
                if period >= 4 and score[home] != score[away]:
                    break
                period += 1
                if period > 12:
                    raise ValueError("Simulation exceeded overtime safety limit")
                clock = 300 if period > 4 else 720
                offense = rng.choice((home, away))
                start_type = "period_start"
            margin = score[offense] - score[away if offense == home else home]
            key, pool = model.candidates(offense, period, clock, margin, start_type)
            broad += key[0] == "all"
            adjusted = offense == team_id and (active_possessions is None
                                                or target_starts < active_possessions)
            row, ess = model.draw(rng, key, pool, weights if adjusted else {})
            minimum_ess = min(minimum_ess, ess)
            if offense == team_id:
                target_starts += 1
            duration = int(row["duration_seconds"])
            if duration < 0 or int(row["offense_points"]) < 0:
                raise ValueError("Historical pool has invalid points or duration")
            zeros = zeros + 1 if duration == 0 else 0
            if zeros > 20:
                raise ValueError("Too many zero-duration possessions")
            elapsed = min(clock, duration)
            if duration <= clock:
                score[offense] += int(row["offense_points"])
                if offense == team_id and (diagnostic_possessions is None
                                            or target_starts <= diagnostic_possessions):
                    sampled_target += 1
                    sampled_duration += duration
                    for name, column in FEATURES.items():
                        sampled_features[name] += int(row[column] > 0)
            clock -= elapsed
            if clock > 0:
                offense = away if offense == home else home
                start_type = row["end_type"]
            steps += 1
        else:
            raise ValueError("Simulation exceeded possession safety limit")
        outcomes.append(dict(path_id=path_id, margin=score[home] - score[away],
                             total=score[home] + score[away],
                             broad_fallback_draws=broad, min_effective_sample_size=minimum_ess))
        outcomes[-1].update(sampled_target_possessions=sampled_target,
                            sampled_duration_seconds=sampled_duration,
                            sampled_feature_counts=dict(sampled_features))
    return outcomes


def run_distributed(spark, pool_rows, state, scenario_weights, team_id,
                    seed, paths_per_side, spread, partitions=32,
                    active_possessions=None, broadcasted_rows=None):
    """Run baseline and any active scenario on Spark executors, then merge."""
    if paths_per_side < 1 or partitions < 1:
        raise ValueError("Path count and partition count must be positive")
    payload = broadcasted_rows or spark.sparkContext.broadcast([dict(row) for row in pool_rows])
    sides = ("baseline", "scenario") if scenario_weights is not None else ("baseline",)
    tasks = [(side, path_id) for side in sides
             for path_id in range(paths_per_side)]

    def simulate_partition(items):
        model = _model_for_broadcast(payload.value) if broadcasted_rows is not None else CompactModel(payload.value)
        grouped = defaultdict(list)
        for side, path_id in items:
            grouped[side].append(path_id)
        for side, path_ids in grouped.items():
            weights = {} if side == "baseline" else scenario_weights
            for outcome in run_paths(model, state, weights, team_id, seed,
                                     path_ids, active_possessions):
                yield side, outcome

    try:
        collected = spark.sparkContext.parallelize(tasks, partitions).mapPartitions(
            simulate_partition).collect()
    finally:
        if broadcasted_rows is None:
            payload.unpersist()
    grouped = defaultdict(list)
    for side, outcome in collected:
        grouped[side].append(outcome)
    if any(len(grouped[side]) != paths_per_side for side in sides):
        raise ValueError("Distributed batches did not return the requested path counts")
    return {side: summarize(grouped[side], spread) for side in sides}


def summarize(outcomes, spread):
    """Merge disjoint path batches into one empirical distribution."""
    if not outcomes:
        raise ValueError("Cannot summarize zero paths")
    ids = [row["path_id"] for row in outcomes]
    if len(ids) != len(set(ids)):
        raise ValueError("Repeated path ID in simulation result")
    margins = [row["margin"] for row in outcomes]
    totals = [row["total"] for row in outcomes]
    count = len(outcomes)
    sampled_target = sum(row["sampled_target_possessions"] for row in outcomes)
    sampled_duration = sum(row["sampled_duration_seconds"] for row in outcomes)
    sampled_features = Counter()
    for row in outcomes:
        sampled_features.update(row["sampled_feature_counts"])
    return dict(runs=count, win_prob_home=sum(x > 0 for x in margins) / count,
                cover_prob_home=sum(x + spread > 0 for x in margins) / count,
                push_prob_home=sum(x + spread == 0 for x in margins) / count,
                margin_mean=sum(margins) / count, total_mean=sum(totals) / count,
                margin_p10=_quantile(margins, .1), margin_p50=_quantile(margins, .5),
                margin_p90=_quantile(margins, .9), total_p10=_quantile(totals, .1),
                total_p50=_quantile(totals, .5), total_p90=_quantile(totals, .9),
                margin_histogram=dict(sorted(Counter((x // 5) * 5 for x in margins).items())),
                total_histogram=dict(sorted(Counter((x // 5) * 5 for x in totals).items())),
                broad_fallback_draws=sum(row["broad_fallback_draws"] for row in outcomes),
                min_effective_sample_size=min(row["min_effective_sample_size"]
                                              for row in outcomes),
                sampled_target_possessions=sampled_target,
                sampled_rates={name: sampled_features[name] / sampled_target
                               if sampled_target else 0 for name in FEATURES},
                sampled_mean_duration=sampled_duration / sampled_target
                if sampled_target else 0)
