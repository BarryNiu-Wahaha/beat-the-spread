"""SimPy replay clock and conditional empirical remaining-game simulation."""

from bisect import bisect_right
from collections import Counter, defaultdict
import math
import random

import simpy


FEATURES = {"3pt": "fg3_attempts", "2pt": "fg2_attempts",
            "turnover": "turnovers", "ft": "offensive_ft_attempts"}
MODEL_VERSION = "simpy_empirical_v2"


def replay_states(game: dict, possessions: list[dict]) -> list[dict]:
    """Expose one observed state at each confirmed possession start and the final."""
    home = int(game["home_team_id"])
    away = int(game["away_team_id"])
    score = {home: 0, away: 0}
    rows = sorted(possessions, key=lambda row: (row["period_no"], row["start_event"]))
    states = []
    env = simpy.Environment()

    def feed():
        for index, row in enumerate(rows):
            team = int(row["offense_team_id"])
            states.append(dict(index=index, period=int(row["period_no"]),
                               clock=int(row["start_seconds_remaining"]),
                               home_score=score[home], away_score=score[away],
                               offense_team_id=team, start_type=row["start_type"],
                               feed_elapsed=env.now))
            yield env.timeout(int(row["duration_seconds"]))
            score[team] += int(row["offense_points"])
        if rows:
            last = rows[-1]
            states.append(dict(index=len(rows), period=int(last["period_no"]),
                               clock=max(0, int(last["start_seconds_remaining"])
                                         - int(last["duration_seconds"])),
                               home_score=score[home], away_score=score[away],
                               offense_team_id=None, start_type=None,
                               feed_elapsed=env.now))

    env.process(feed())
    env.run()
    return states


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


class SampleModel:
    """Index paired historical possessions by progressively broader states."""

    def __init__(self, samples):
        if not samples:
            raise ValueError("No historical possessions available")
        self.samples = [row for row in samples if row["end_type"] != "period_end"]
        if not self.samples:
            raise ValueError("No reusable historical possessions; period-ending records are excluded")
        self.excluded_period_end = len(samples) - len(self.samples)
        self.has_base_weights = False
        for row in self.samples:
            weight = float(row.get("base_weight", 1.0))
            if not math.isfinite(weight) or weight <= 0:
                raise ValueError("Historical game weights must be positive and finite")
            self.has_base_weights |= weight != 1.0
        self.groups = defaultdict(list)
        for index, row in enumerate(self.samples):
            for key in _keys(int(row["offense_team_id"]), row["period_no"],
                             row["start_seconds_remaining"], row["start_margin_offense"],
                             row["start_type"]):
                self.groups[key].append(index)
        self.weighted = {}

    def candidates(self, team, period, clock, margin, start_type):
        keys = _keys(team, period, clock, margin, start_type)
        for key in keys[:-1]:
            rows = self.groups.get(key, ())
            if len(rows) >= 30:
                return key, rows
        return keys[-1], self.groups[keys[-1]]

    def draw(self, rng, key, rows, weights, adjusted):
        active_weights = {name: value for name, value in weights.items()
                          if adjusted and value != 1}
        if not self.has_base_weights and not active_weights:
            return self.samples[rows[rng.randrange(len(rows))]], len(rows)
        cache_key = (key, tuple(sorted(active_weights.items())))
        if cache_key not in self.weighted:
            cumulative = []
            total = 0.0
            squared = 0.0
            for index in rows:
                row = self.samples[index]
                weight = float(row.get("base_weight", 1.0))
                for name, column in FEATURES.items():
                    if int(row[column]) > 0:
                        weight *= active_weights.get(name, 1.0)
                duration = int(row["duration_seconds"])
                weight *= active_weights.get("pace", 1.0) ** max(-3, min(3, (12 - duration) / 12))
                total += weight
                squared += weight * weight
                cumulative.append(total)
            if total <= 0:
                raise ValueError("No positive sample weight for this state")
            self.weighted[cache_key] = (cumulative, total, total * total / squared)
        cumulative, total, effective_size = self.weighted[cache_key]
        choice = bisect_right(cumulative, rng.random() * total)
        return self.samples[rows[min(choice, len(rows) - 1)]], effective_size


def _quantile(values, fraction):
    ordered = sorted(values)
    return ordered[round((len(ordered) - 1) * fraction)]


def _histogram(values):
    """Count outcomes in five-point bins, retaining signed margin bins."""
    return dict(sorted(Counter((value // 5) * 5 for value in values).items()))


def simulate_remaining(state: dict, samples: list[dict] | SampleModel,
                       weights: dict, team_id: int, seed: int, runs: int,
                       spread: float, active_possessions: int | None = None) -> dict:
    """Sample complete remaining paths from one confirmed possession start."""
    if runs < 1:
        raise ValueError("runs must be positive")
    if weights.get("pace", 1) <= 0:
        raise ValueError("Pace weight must be greater than zero")
    if active_possessions is not None and active_possessions < 0:
        raise ValueError("active_possessions cannot be negative")
    allowed = set(FEATURES) | {"pace"}
    if set(weights) - allowed or any(not 0 <= value <= 3 for value in weights.values()):
        raise ValueError("Weights must be between 0 and 3 for the five supported controls")
    model = samples if isinstance(samples, SampleModel) else SampleModel(samples)
    rng = random.Random(seed)
    home = int(state.get("home_team_id", 1))
    away = int(state.get("away_team_id", 2))
    if int(team_id) not in (home, away):
        raise ValueError("Adjusted team must be in the game")
    margins, totals = [], []
    sampled = defaultdict(int)
    possession_count = 0
    fallback_count = 0
    minimum_effective_size = float("inf")
    for _ in range(runs):
        score = {home: int(state["home_score"]), away: int(state["away_score"])}
        period = int(state["period"])
        clock = int(state["clock"])
        offense = int(state["offense_team_id"])
        start_type = state["start_type"]
        env = simpy.Environment()

        def path():
            nonlocal clock, period, offense, start_type, possession_count, fallback_count
            nonlocal minimum_effective_size
            steps, zeros = 0, 0
            target_starts = 0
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
                fallback_count += key[0] == "all"
                adjusted = offense == team_id and (active_possessions is None
                                                   or target_starts < active_possessions)
                row, effective_size = model.draw(rng, key, pool, weights, adjusted)
                minimum_effective_size = min(minimum_effective_size, effective_size)
                if offense == team_id:
                    target_starts += 1
                duration = int(row["duration_seconds"])
                if duration < 0 or int(row["offense_points"]) < 0:
                    raise ValueError("Historical pool contains invalid points or duration")
                if duration == 0:
                    zeros += 1
                    if zeros > 20:
                        raise ValueError("Too many zero-duration possessions in one path")
                else:
                    zeros = 0
                elapsed = min(clock, duration)
                yield env.timeout(elapsed)
                if duration <= clock:
                    score[offense] += int(row["offense_points"])
                    if offense == team_id:
                        possession_count += 1
                        for name, column in FEATURES.items():
                            sampled[name] += int(row[column] > 0)
                        sampled["duration"] += duration
                clock -= elapsed
                if clock > 0:
                    offense = away if offense == home else home
                    start_type = row["end_type"]
                steps += 1
            else:
                raise ValueError("Simulation exceeded possession safety limit")

        env.process(path())
        env.run()
        margins.append(score[home] - score[away])
        totals.append(score[home] + score[away])
    wins = sum(margin > 0 for margin in margins)
    pushes = sum(margin + spread == 0 for margin in margins)
    covers = sum(margin + spread > 0 for margin in margins)
    warnings = []
    if minimum_effective_size < 30:
        warnings.append(f"Low effective sample size: {minimum_effective_size:.1f} in at least one state")
    if fallback_count:
        warnings.append(f"Broad historical fallback used for {fallback_count} sampled possessions")
    return dict(model_version=MODEL_VERSION, runs=runs, seed=seed,
                win_prob_home=wins / runs, push_prob_home=pushes / runs,
                cover_prob_home=covers / runs, margin_mean=sum(margins) / runs,
                total_mean=sum(totals) / runs,
                margin_p10=_quantile(margins, .1), margin_p50=_quantile(margins, .5),
                margin_p90=_quantile(margins, .9), total_p10=_quantile(totals, .1),
                total_p50=_quantile(totals, .5), total_p90=_quantile(totals, .9),
                margin_histogram=_histogram(margins), total_histogram=_histogram(totals),
                sampled_possessions=possession_count,
                sampled_rates={name: sampled[name] / possession_count if possession_count else 0
                               for name in FEATURES},
                sampled_mean_duration=sampled["duration"] / possession_count if possession_count else 0,
                broad_fallback_draws=fallback_count,
                min_effective_sample_size=minimum_effective_size,
                reusable_historical_samples=len(model.samples), warnings=warnings)


def precompute_baselines(game: dict, possessions: list[dict],
                         samples: list[dict], runs: int = 250,
                         spread: float = -6.5) -> list[dict]:
    """Cache one experimental baseline at each confirmed replay start."""
    model = SampleModel(samples)
    forecasts = []
    for state in replay_states(game, possessions)[:-1]:
        start = {**state, "home_team_id": int(game["home_team_id"]),
                 "away_team_id": int(game["away_team_id"])}
        result = simulate_remaining(start, model, {}, int(game["home_team_id"]),
                                    100000 + state["index"], runs, spread)
        forecasts.append({"state_index": state["index"], **result})
    return forecasts
