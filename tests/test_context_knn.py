import json
import random
import unittest
from types import SimpleNamespace

import numpy as np
import pandas as pd

from scripts.game_monitor.context_forecast import LocalContextService
from scripts.simulation.context_data import split_games, complete_replays, state_from_row
from scripts.simulation.context_knn import ContextModel, ContextIndex, cell_key
from scripts.simulation.context_references import references, analytic_scorer
from scripts.simulation.emr_simulation_engine import run_paths
from scripts.simulation.evaluate_context import crps, forecast_metrics, summarize


def fixture():
    rows = []
    for team in (1, 2):
        for start in ("made_free_throw", "turnover"):
            for i in range(80):
                shot = i % 2
                rows.append(dict(period_no=4, start_seconds_remaining=50,
                                 start_margin_offense=1, start_type=start,
                                 offense_team_id=team, is_home_offense=team == 1,
                                 defense_team_id=3-team, mass=1.,
                                 offense_points=shot * 3, duration_seconds=5 + 10 * shot,
                                 end_type="made_shot" if shot else "defensive_rebound",
                                 fg2_attempts=1-shot, fg3_attempts=shot, turnovers=0,
                                 offensive_ft_attempts=0))
    return pd.DataFrame(rows)


class ContextTests(unittest.TestCase):
    def setUp(self):
        self.data = fixture()
        self.index = ContextIndex(self.data)
        self.model = ContextModel(self.index, 1, 2, ("venue", "offense", "defense"), 1)

    def test_excludes_prior_study_and_respects_dates(self):
        ids = ["a", "b", "c", "0022201219", "0022201224"]
        dates = ["2022-12-31", "2023-01-01", "2023-03-01", "2023-04-09", "2023-04-09"]
        games = pd.DataFrame({"game_id": ids, "game_date": pd.to_datetime(dates)})
        for split, expected in zip(["train", "validation", "holdout"], "abc"):
            self.assertEqual(list(split_games(games, split).game_id), [expected])

    def test_reconcile_technical_points_only_after_period(self):
        rows = pd.DataFrame([dict(game_id="g", home_team_id=1, away_team_id=2,
                                  period_no=p, start_type="period_start", duration_seconds=720,
                                  start_seconds_remaining=720, offense_team_id=1,
                                  start_margin_offense=p-1 + int(p>1), offense_points=1,
                                  is_home_offense=True, home_final=5, away_final=0)
                             for p in range(1, 5)])
        tech = pd.DataFrame([dict(game_id="g", period_no=1, team_id=1, technical_points=1)])
        replay = complete_replays(rows, tech)
        self.assertEqual([state_from_row(row)["home_score"] for row in replay.itertuples()],
                         [0, 2, 3, 4])
        rows["home_final"] = 4
        self.assertTrue(complete_replays(rows, tech).empty)

    def test_previous_ft_is_a_start_type_and_does_not_force_free_throws(self):
        key, pool = self.model.candidates(1, 4, 50, 1, "made_free_throw")
        self.assertEqual(pool[0][0][-1], "made_free_throw")
        row, ess = self.model.draw(random.Random(7), key, pool, {"3pt": 0.})
        self.assertEqual((row["offensive_ft_attempts"], row["offense_points"]), (0, 0))
        self.assertAlmostEqual(ess, 80)
        with self.assertRaises(ValueError):
            self.model.draw(random.Random(7), key, pool, {"3pt": 0., "2pt": 0.})

    def test_analytic_censoring_and_legacy_predictions(self):
        key = cell_key(4, 8, 1, "turnover")
        probs = self.index.probabilities(key, 8, 1, np.ones(25))
        np.testing.assert_allclose(probs[:2], [.5, .5])
        row = SimpleNamespace(offense_team_id=1, period_no=4, start_seconds_remaining=8,
                              start_margin_offense=1, start_type="turnover")
        for model in references(self.data).values():
            np.testing.assert_allclose(analytic_scorer(model)(row), probs)

    def test_matchup_neutral_for_unknown_team(self):
        ratio = self.index.ratios(("defense", "offense"), 11, 22, True)
        np.testing.assert_allclose(ratio, 1)

    def test_reproducibility_and_unchanged_baseline(self):
        state = dict(home_team_id=1, away_team_id=2, home_score=75, away_score=70,
                     offense_team_id=1, period=4, clock=50, start_type="turnover")
        baseline = run_paths(self.model, state, {}, 1, 1234, range(30))
        run_paths(self.model, state, {"3pt": 1.25}, 1, 1234, range(30), 5)
        self.assertEqual(baseline, run_paths(self.model, state, {}, 1, 1234, range(30)))
        self.assertEqual(len(baseline), 30)

    def test_scoring_and_paired_bootstrap(self):
        self.assertEqual(crps([1, 3], 1), .5)
        metrics = forecast_metrics([{"margin": 1, "total": 11}], 6, 5)
        self.assertEqual(metrics["joint_crps"], 0)
        frame = pd.DataFrame([dict(game_id="g", period=p, engine=e, paths=1,
                                   next_brier=.3, **metrics)
                              for e in ("control", "context_knn_v2") for p in range(1, 5)])
        protocol = dict(references=["control"], paths=1, seed=1, bootstrap_draws=20)
        report = summarize(frame, protocol)
        self.assertEqual(report["paired_delta_and_95pct"]["control"]["brier"], [0., 0., 0.])
        with self.assertRaises(ValueError):
            summarize(frame.iloc[1:], protocol)

    def test_local_service_keeps_scenarios_separate_and_serializable(self):
        game = dict(game_id="g", home_team_id=1, away_team_id=2, game_date="2023-03-01")
        lock = dict(training_cutoff="2023-01-01", version="context_knn_v2",
                    selected=dict(features=["defense"], k=3), evaluation=dict(paths=40))
        with self.assertRaises(ValueError):
            LocalContextService(dict(game, game_date="2022-01-01"), self.index, lock)
        service = LocalContextService(game, self.index, lock)
        state = dict(home_team_id=1, away_team_id=2, home_score=90, away_score=70, period=4,
                     clock=10, offense_team_id=1, start_type="turnover")
        request = dict(request_id="one", game_id="g", model_version=service.version,
                       team_id=1, state_index=0, state=state, weights={"3pt": 1.25},
                       seed=82, spread=-6.5)
        try:
            service.send(None, None, request)
            service.coordinator.future.result(timeout=5)
            reply = service.receive(None, None)
            self.assertEqual(reply["status"], "ready", reply.get("error"))
            self.assertEqual(reply["model_version"], service.version)
            self.assertEqual(reply["result"]["scenario"]["runs"], 40)
            json.dumps(reply, allow_nan=False)
            del request["weights"]
            service.send(None, None, dict(request, request_id="two"))
            service.coordinator.future.result(timeout=5)
            baseline = service.receive(None, None)["result"]
            self.assertNotIn("scenario", baseline)
            self.assertEqual(baseline["baseline"], reply["result"]["baseline"])
        finally:
            service.close()
