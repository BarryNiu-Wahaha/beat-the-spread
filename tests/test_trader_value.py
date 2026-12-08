"""Offline accounting and experiment-integrity checks."""

import unittest

from scripts.simulation import trader_value as value


def replay_fixture():
    rows = []
    for index in range(200):
        rows.append(dict(period_no=index // 50 + 1, start_event=index * 2,
                         end_event=index * 2 + 1,
                         start_seconds_remaining=720 - (index % 50) * 10,
                         duration_seconds=10, offense_team_id=1 if index % 2 == 0 else 2,
                         offense_points=2 if index % 2 == 0 else 1,
                         start_type="change_of_possession", fg3_attempts=index % 3 == 0,
                         fg2_attempts=1, turnovers=0, offensive_ft_attempts=0))
    game = dict(game_id="fixture", home_team_id=1, away_team_id=2,
                home_final=200, away_final=100)
    return game, rows


class TraderValueTests(unittest.TestCase):
    def test_ten_disjoint_windows_and_state_has_no_future_score(self):
        game, rows = replay_fixture()
        decisions = value.decision_states(game, rows, 200)
        self.assertEqual(len(decisions), 10)
        used = []
        for decision in decisions:
            used.extend(decision["window_indices"])
            self.assertEqual(decision["state"]["home_score"], decision["replay_index"])
            self.assertEqual(len(decision["window_indices"]), 10)
        self.assertEqual(len(set(used)), 100)
        self.assertEqual([d["feature"] for d in decisions[:5]],
                         ["3pt", "2pt", "turnover", "ft", "pace"])

    def test_invalid_replay_fails_instead_of_silently_reordering(self):
        game, rows = replay_fixture()
        rows[1]["start_seconds_remaining"] = 721
        with self.assertRaises(ValueError):
            value.decision_states(game, rows, 200)

    def test_score_count_and_insufficient_windows_fail(self):
        game, rows = replay_fixture()
        for altered_game, altered_rows, count in (
                ({**game, "home_final": 201}, rows, 200),
                (game, rows, 199), (game, rows[:100], 100)):
            with self.assertRaises(ValueError):
                value.decision_states(altered_game, altered_rows, count)

    def test_pace_direction_is_reversed_and_ties_are_not_counted_correct(self):
        self.assertEqual(value.judgment_direction("pace", 8, 12), 1)
        self.assertEqual(value.judgment_direction("3pt", .2, .4), -1)
        with self.assertRaises(ValueError):
            value.judgment_direction("3pt", .4, .4)

    def test_exact_seventy_percent_in_every_mask_and_seeded(self):
        masks = value.correctness_masks(42, 20)
        self.assertEqual(masks, value.correctness_masks(42, 20))
        self.assertTrue(all(len(mask) == 7 and len(set(mask)) == 7 for mask in masks))
        self.assertGreater(len({tuple(mask) for mask in masks}), 1)

    def test_correct_and_wrong_calls_use_opposite_fixed_weights(self):
        self.assertEqual(value.scenario_side(1, True), "up")
        self.assertEqual(value.scenario_side(1, False), "down")
        self.assertEqual(value.scenario_side(-1, True), "down")
        self.assertEqual(value.scenario_side(-1, False), "up")

    def test_decimal_payout_includes_principal_and_two_outcomes(self):
        home = value.settle_market(.5, 100000, .7, True)
        away = value.settle_market(.5, 100000, .7, False)
        self.assertAlmostEqual(home["payout"], 133700)
        self.assertAlmostEqual(home["profit"], -33700)
        self.assertAlmostEqual(away["profit"], 42700)
        self.assertAlmostEqual(home["overround"], 1 / .955 - 1)

    def test_clipping_keeps_prices_valid_and_rejects_invalid_money(self):
        row = value.settle_market(1, 100, .5, True)
        self.assertTrue(row["probability_clipped"])
        self.assertGreater(row["away_odds"], 1)
        for probability, handle, share in ((float("nan"), 100, .5),
                                           (.5, -1, .5), (.5, 100, 1.1)):
            with self.assertRaises(ValueError):
                value.settle_market(probability, handle, share, True)

    def test_predictive_scores_use_actual_winner_not_scenario_probability(self):
        game, _ = replay_fixture()
        summary = dict(win_prob_home=.7, margin_mean=90, total_mean=305)
        metrics = value.forecast_metrics(summary, game)
        self.assertAlmostEqual(metrics["brier"], .09)
        self.assertEqual(metrics["margin_absolute_error"], 10)
        self.assertEqual(metrics["total_absolute_error"], 5)

    def test_report_does_not_multiply_handle_or_cost_by_checkpoints(self):
        config = value.default_config()
        config.update(games=[dict(game_id="fixture")], mask_repeats=2,
                      handles_per_game=[100000], home_stake_fractions=[.7],
                      scenario_volume_retention=[1], batch_costs=[1000])
        game, _ = replay_fixture()
        baseline = dict(win_prob_home=.5, margin_mean=90, total_mean=305)
        scenario = {**baseline, "win_prob_home": .6}
        evidence = [dict(game=game, decision=i, feature="3pt", direction=1,
                         baseline=baseline, up=scenario, down=scenario)
                    for i in range(10)]
        report = value.build_report(config, evidence)
        self.assertEqual(len(report["ledgers"]), 2)
        self.assertEqual(len(report["game_ledgers"]), 2)
        self.assertEqual(report["game_ledgers"][0]["baseline_handle"], 100000)
        for row in report["ledgers"]:
            self.assertEqual(row["baseline_handle"], 100000)
            self.assertEqual(row["scenario_handle"], 100000)
            self.assertEqual(row["cost"], 1000)
            self.assertAlmostEqual(row["baseline_profit"], -33700)
            self.assertAlmostEqual(row["incremental_profit"], 22283.3333333333)
            self.assertAlmostEqual(row["roi"], (row["incremental_profit"] - 1000) / 1000)
        self.assertFalse(report["measured_trader_skill"])

    def test_pricing_config_rejects_decimal_odds_below_one(self):
        config = value.default_config()
        config["probability_clip"] = .02
        with self.assertRaises(ValueError):
            value.validate_config(config)


if __name__ == "__main__":
    unittest.main()
