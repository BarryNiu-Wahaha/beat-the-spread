"""Offline checks for the compact EMR simulation model."""

import random
import unittest

from scripts.simulation.emr_simulation_engine import (CompactModel, run_distributed,
                                                     run_paths, summarize)


def pool_row(group_type, team_id=None, period_key=None, time_bin=None,
             margin_bin=None, start_type=None, points=2, duration=10,
             mass=10.0, count=10):
    return dict(group_type=group_type, team_id=team_id, period_key=period_key,
                time_bin=time_bin, margin_bin=margin_bin, start_type=start_type,
                offense_points=points, duration_seconds=duration,
                fg2_attempts=1, fg3_attempts=0, offensive_ft_attempts=0,
                turnovers=0, end_type="made_shot", sample_count=count,
                base_mass=mass, base_mass_sq=mass * mass / count)


STATE = dict(index=3, home_team_id=1, away_team_id=2, home_score=50,
             away_score=49, period=4, clock=8, offense_team_id=1,
             start_type="period_start")


class CompactEngineTests(unittest.TestCase):
    def test_conditional_fallback_prefers_sufficient_team_pool(self):
        model = CompactModel([pool_row("team", 1, 4, 0, 0, "period_start", count=30),
                              pool_row("all", count=100)])
        key, pool = model.candidates(1, 4, 8, 1, "period_start")
        self.assertEqual(key[0], "team")
        self.assertEqual(len(pool), 1)

    def test_insufficient_team_pool_falls_back_to_all(self):
        model = CompactModel([pool_row("team", 1, 4, 0, 0, "period_start", count=29),
                              pool_row("all", count=100)])
        key, _ = model.candidates(1, 4, 8, 1, "period_start")
        self.assertEqual(key[0], "all")

    def test_low_effective_team_pool_uses_wider_state_pool(self):
        team = pool_row("team", 1, 4, 0, 0, "period_start", count=30)
        team["base_mass_sq"] = 10.0  # 30 raw rows but only 10 effective rows.
        state = pool_row("state", None, 4, 0, 0, "period_start", count=60)
        model = CompactModel([team, state, pool_row("all", count=100)])

        key, pool = model.candidates(1, 4, 8, 1, "period_start")

        self.assertEqual(key[0], "state")
        self.assertEqual(model.draw(random.Random(1), key, pool, {})[1], 60)

    def test_trader_feature_multiplier_changes_relative_mass(self):
        class FixedRandom:
            def random(self):
                return .7

        first = pool_row("all", points=3)
        first["fg3_attempts"] = 1
        second = pool_row("all", points=2)
        model = CompactModel([first, second])
        key, pool = model.candidates(1, 4, 8, 1, "period_start")
        self.assertEqual(model.draw(FixedRandom(), key, pool, {})[0]["offense_points"], 2)
        self.assertEqual(model.draw(FixedRandom(), key, pool, {"3pt": 3})[0]["offense_points"], 3)

    def test_complete_paths_are_seeded_and_have_exact_count(self):
        model = CompactModel([pool_row("all", points=2, duration=10, count=100)])
        first = run_paths(model, STATE, {}, 1, seed=42, path_ids=range(10))
        second = run_paths(model, STATE, {}, 1, seed=42, path_ids=range(10))
        self.assertEqual(first, second)
        self.assertEqual(len(first), 10)
        self.assertTrue(all(row["margin"] == 1 for row in first))
        self.assertTrue(all(row["total"] == 99 for row in first))
        self.assertEqual(summarize(first, -6.5)["runs"], 10)

    def test_reports_realized_trader_feature_rates_with_denominator(self):
        model = CompactModel([pool_row("all", points=2, duration=10, count=100)])
        state = {**STATE, "clock": 10}
        summary = summarize(run_paths(model, state, {}, 1, seed=42,
                                      path_ids=range(3)), -6.5)
        self.assertEqual(summary["sampled_target_possessions"], 3)
        self.assertEqual(summary["sampled_rates"]["2pt"], 1.0)
        self.assertEqual(summary["sampled_mean_duration"], 10.0)

    def test_diagnostic_horizon_counts_only_first_home_starts_without_truncating_game(self):
        model = CompactModel([pool_row("all", points=2, duration=10, count=100)])
        state = {**STATE, "clock": 60}
        complete = run_paths(model, state, {}, 1, seed=42, path_ids=range(2))
        limited = run_paths(model, state, {}, 1, seed=42, path_ids=range(2),
                            diagnostic_possessions=1)
        self.assertEqual(sum(row["sampled_target_possessions"] for row in complete), 6)
        self.assertEqual(sum(row["sampled_target_possessions"] for row in limited), 2)
        self.assertEqual([(r["margin"], r["total"]) for r in complete],
                         [(r["margin"], r["total"]) for r in limited])
        self.assertEqual(summarize(limited, 0)["sampled_mean_duration"], 10)

    def test_distributed_batches_merge_exact_path_counts(self):
        class Broadcast:
            def __init__(self, value):
                self.value = value

            def unpersist(self):
                pass

        class Rdd:
            def __init__(self, rows):
                self.rows = rows

            def mapPartitions(self, operation):
                return Rdd(list(operation(iter(self.rows[:7])))
                           + list(operation(iter(self.rows[7:]))))

            def collect(self):
                return self.rows

        class Context:
            def broadcast(self, value):
                return Broadcast(value)

            def parallelize(self, rows, partitions):
                return Rdd(rows)

        class Spark:
            sparkContext = Context()

        output = run_distributed(Spark(), [pool_row("all", count=100)], STATE,
                                 {"3pt": 1.2}, 1, 42, 10, -6.5, partitions=2)
        self.assertEqual(output["baseline"]["runs"], 10)
        self.assertEqual(output["scenario"]["runs"], 10)
        self.assertEqual(output["baseline"]["margin_histogram"], {0: 10})
        baseline_only = run_distributed(Spark(), [pool_row("all", count=100)],
                                        STATE, None, 1, 42, 10, -6.5, partitions=2)
        self.assertEqual(set(baseline_only), {"baseline"})


if __name__ == "__main__":
    unittest.main()
