"""Offline V5 serving checks with synthetic score pairs and no study files."""
import json
import unittest
from unittest.mock import Mock, patch

import numpy as np

from scripts.game_monitor.calibration_forecast import LocalCalibrationService, path_digest, weighted_summary
from scripts.game_monitor.forecast_request import build_forecast_request
from scripts.game_monitor.web_api import GameDeskAPI


def outcome(i, margin, total, n, events):
    return dict(path_id=i, margin=margin, total=total, sampled_target_possessions=n,
                sampled_duration_seconds=n * (10 + 2*i), sampled_feature_counts={"3pt": events},
                min_effective_sample_size=80)


class TestCalibrationForecast(unittest.TestCase):
    def setUp(self):
        self.pairs = np.array([[-3, 191], [2, 192], [7, 201]])
        self.outcomes = [outcome(0, -3, 191, 2, 1), outcome(1, 2, 192, 3, 2), outcome(2, 7, 201, 1, 1)]
        self.game = dict(game_id="synthetic", home_team_id=1, away_team_id=2)
        self.state = dict(index=0, period=1, clock=720, home_score=0, away_score=0, offense_team_id=1,
                          home_team_id=1, away_team_id=2, start_type="period_start")

    def test_pair_probabilities_intervals_and_weighted_possession_denominators(self):
        summary = weighted_summary(self.outcomes, self.pairs, np.array([.2, .3, .5]), -2)
        self.assertAlmostEqual(summary["win_prob_home"], .8)
        self.assertAlmostEqual(summary["cover_prob_home"], .5)
        self.assertAlmostEqual(summary["push_prob_home"], .3)
        self.assertAlmostEqual(summary["margin_mean"], 3.5)
        self.assertEqual((summary["total_p10"], summary["total_p90"]), (191, 201))
        self.assertAlmostEqual(summary["margin_histogram"][-5], .2)
        self.assertAlmostEqual(sum(summary["total_histogram"].values()), 1.)
        self.assertEqual(summary["sampled_target_possessions"], 6)
        self.assertAlmostEqual(summary["sampled_rates"]["3pt"], 1.3 / 1.8)
        self.assertAlmostEqual(summary["sampled_mean_duration"], (4 + 10.8 + 7) / 1.8)
        self.assertAlmostEqual(summary["path_ess"], 1 / .38)
        json.dumps(summary, allow_nan=False)

    def test_reject_carryover_across_missing_possessions(self):
        send = Mock()
        states = [self.state, dict(self.state, index=1, period=2, clock=334)]
        api = GameDeskAPI(None, "test", checkpoints=(self.game, states), send=send)
        request = dict(state_index=1, scenario=dict(team=1, weights={"pace":1.25},
                      horizon="Next 5 team possessions", spread=-2, activation_index=0))
        with self.assertRaisesRegex(ValueError, "each checkpoint"):
            api.submit_forecast(request)
        with self.assertRaisesRegex(ValueError, "confirmed possession"):
            api.submit_forecast(dict(state_index=2))
        send.assert_not_called()

    @patch("scripts.game_monitor.calibration_forecast.RosterModel")
    def test_frozen_draws_stale_requests_and_neutral_scenario(self, model):
        service = object.__new__(LocalCalibrationService)
        service.game, service.states = self.game, [self.state]
        service.starts = [dict(label="q1_open", seq=0, state=self.state, baseline=path_digest(self.pairs))]
        service.mapping = {"q1_open": {}}
        service.factors, service.index, service.rules, service.paths = {}, None, {}, 3
        service.coordinator = Mock()
        service.coordinator.snapshot.return_value = {"revision": 1}
        model.return_value.simulate.return_value = self.outcomes
        scenario = dict(team=2, weights={"3pt":1.0}, horizon="Next 5 team possessions", spread=-2)
        request = build_forecast_request(self.game, self.state, scenario, service.version)
        request.update(revision=1)
        self.assertIsNone(service.run(dict(request, revision=0)))
        model.return_value.simulate.assert_not_called()
        result = service.run(request)
        self.assertEqual(result["baseline"], result["scenario"])
        self.assertEqual(result["scenario"], result["raw_scenario"])
        self.assertEqual(model.return_value.simulate.call_args.kwargs["diagnostic_possessions"], 5)
        with self.assertRaisesRegex(ValueError, "checkpoint"):
            service.run(dict(request, state=dict(request["state"], home_score=100)))
        service.starts[0]["baseline"] = "mismatch"
        with self.assertRaisesRegex(ValueError, "Baseline paths"):
            service.run(request)


if __name__ == "__main__":
    unittest.main()
