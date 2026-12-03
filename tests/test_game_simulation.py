"""Behavioral checks for the SimPy mock feed and empirical paths."""

import unittest

from scripts.simulation.game_simulation import precompute_baselines, replay_states, simulate_remaining


GAME = dict(home_team_id=1, away_team_id=2, home_final=2, away_final=3)


def possession(team, points, clock, duration, event, period=1, fg3=0):
    return dict(game_id="g", period_no=period, start_event=event, end_event=event + 1,
                offense_team_id=team, is_home_offense=team == 1,
                start_seconds_remaining=clock, start_margin_offense=0,
                start_type="made_shot", end_type="made_shot", offense_points=points,
                duration_seconds=duration, fg2_attempts=0, fg3_attempts=fg3,
                offensive_ft_attempts=0, turnovers=0)


class ReplayTests(unittest.TestCase):
    def test_replay_exposes_confirmed_starts_and_final_score(self):
        rows = [possession(2, 3, 20, 10, 1), possession(1, 2, 10, 10, 2)]
        states = replay_states(GAME, rows)
        self.assertEqual([(s["home_score"], s["away_score"], s["clock"])
                          for s in states], [(0, 0, 20), (0, 3, 10), (2, 3, 0)])
        self.assertEqual(states[1]["offense_team_id"], 1)

    def test_same_clock_possessions_remain_ordered(self):
        rows = [possession(2, 0, 10, 0, 1), possession(1, 2, 10, 10, 2)]
        states = replay_states(GAME, rows)
        self.assertEqual([s["index"] for s in states], [0, 1, 2])
        self.assertEqual(states[1]["clock"], 10)

    def test_baselines_cover_confirmed_starts_only(self):
        rows = [possession(2, 3, 20, 10, 1, period=4),
                possession(1, 2, 10, 10, 2, period=4)]
        samples = [possession(1, 2, 13, 13, 3, period=4)]
        forecasts = precompute_baselines(GAME, rows, samples, runs=3)
        self.assertEqual(len(forecasts), 2)
        self.assertEqual([row["state_index"] for row in forecasts], [0, 1])


class SimulationTests(unittest.TestCase):
    def setUp(self):
        self.state = dict(period=4, clock=10, home_score=0, away_score=0,
                          offense_team_id=1, start_type="made_shot")
        self.samples = [possession(1, 0, 10, 10, 1),
                        possession(1, 3, 10, 10, 2, fg3=1)]

    def test_same_seed_and_neutral_weights_reproduce_baseline(self):
        a = simulate_remaining(self.state, self.samples, {}, 1, 42, 100, -1.5)
        b = simulate_remaining(self.state, self.samples, {"3pt": 1, "pace": 1},
                               1, 42, 100, -1.5)
        self.assertEqual(a, b)
        self.assertEqual(sum(a["margin_histogram"].values()), 100)
        self.assertEqual(sum(a["total_histogram"].values()), 100)

    def test_three_point_weight_changes_realized_rate(self):
        base = simulate_remaining(self.state, self.samples, {}, 1, 21, 500, -1.5)
        more = simulate_remaining(self.state, self.samples, {"3pt": 3}, 1, 21, 500, -1.5)
        self.assertGreater(more["sampled_rates"]["3pt"], base["sampled_rates"]["3pt"] + 0.15)

    def test_historical_game_weights_apply_to_baseline_and_scenario(self):
        samples = [{**self.samples[0], "base_weight": 1.0},
                   {**self.samples[1], "base_weight": 9.0}]
        baseline = simulate_remaining(self.state, samples, {}, 1, 21, 500, -1.5)
        neutral = simulate_remaining(self.state, samples, {"3pt": 1}, 1, 21, 500, -1.5)
        self.assertEqual(baseline, neutral)
        self.assertGreater(baseline["sampled_rates"]["3pt"], .8)
        self.assertEqual(baseline["model_version"], "simpy_empirical_v2")

    def test_possession_ending_after_buzzer_does_not_score(self):
        state = {**self.state, "clock": 5, "home_score": 1}
        samples = [possession(1, 3, 10, 10, 1, fg3=1)]
        result = simulate_remaining(state, samples, {}, 1, 7, 10, -1.5)
        self.assertEqual(result["margin_mean"], 1)
        self.assertEqual(result["total_mean"], 1)

    def test_zero_effective_possessions_matches_baseline(self):
        base = simulate_remaining(self.state, self.samples, {}, 1, 99, 50, -1.5)
        inactive = simulate_remaining(self.state, self.samples, {"3pt": 3}, 1, 99,
                                      50, -1.5, active_possessions=0)
        self.assertEqual(inactive["margin_mean"], base["margin_mean"])
        self.assertEqual(inactive["sampled_rates"], base["sampled_rates"])

    def test_zero_pace_has_clear_validation_error(self):
        with self.assertRaisesRegex(ValueError, "Pace"):
            simulate_remaining(self.state, self.samples, {"pace": 0}, 1, 3, 10, -1.5)

    def test_concentrated_weights_warn_about_effective_sample_size(self):
        state = {**self.state, "home_score": 1}
        result = simulate_remaining(state, self.samples, {"3pt": 0}, 1, 3, 10, -1.5)
        self.assertEqual(result["min_effective_sample_size"], 1)
        self.assertTrue(any("effective sample" in warning.lower() for warning in result["warnings"]))

    def test_period_end_records_are_not_reused_mid_period(self):
        state = {**self.state, "clock": 20, "home_score": 1}
        terminal = {**possession(1, 3, 10, 10, 1, period=4),
                    "end_type": "period_end"}
        with self.assertRaisesRegex(ValueError, "period-ending"):
            simulate_remaining(state, [terminal], {}, 1, 3, 10, -1.5)


if __name__ == "__main__":
    unittest.main()
