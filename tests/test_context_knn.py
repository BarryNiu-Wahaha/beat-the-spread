import json
import random
import tempfile
from hashlib import sha256
from pathlib import Path
import unittest
from types import SimpleNamespace

import numpy as np
import pandas as pd

from scripts.game_monitor.context_forecast import LocalContextService
from scripts.simulation.context_artifact import export, load_index
from scripts.simulation.context_data import split_games, complete_replays, state_from_row
from scripts.simulation.context_knn import ContextModel, ContextIndex, cell_key
from scripts.simulation.context_references import references, analytic_scorer
from scripts.simulation.emr_simulation_engine import run_paths
from scripts.simulation.endgame_context import EndgameModel, estimate_factors, is_close
from scripts.simulation.evaluate_context import crps, forecast_metrics, summarize
from scripts.simulation.report_context import verify_lock_bytes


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


class ReportTests(unittest.TestCase):
    def test_only_line_endings_can_change_in_frozen_lock(self):
        lf = b'{"k": 7}\n'
        crlf = lf.replace(b"\n", b"\r\n")
        verify_lock_bytes(lf, sha256(crlf).hexdigest())
        verify_lock_bytes(crlf, sha256(lf).hexdigest())
        with self.assertRaises(ValueError):
            verify_lock_bytes(lf.replace(b"7", b"3"), sha256(crlf).hexdigest())


class EndgameTests(unittest.TestCase):
    def setUp(self):
        self.data = fixture()
        self.data["offensive_ft_attempts"] = self.data.fg3_attempts * 2
        self.index = ContextIndex(self.data)
        self.model = EndgameModel(self.index, 1, 2, (), 1, {-1: .5, 0: 1., 1: 2.})

    def test_state_gate_uses_the_current_offensive_margin(self):
        self.assertTrue(is_close(4, 60, -2))
        self.assertTrue(is_close(5, 1, 2))
        for state in [(3, 10, 1), (4, 61, 1), (4, 0, 0), (4, 30, -3), (4, 30, 3)]:
            self.assertFalse(is_close(*state))

    def test_signed_odds_shrink_and_leave_unseen_group_neutral(self):
        self.data["start_margin_offense"] = np.where(self.data.offensive_ft_attempts > 0, 1, -1)
        factors = estimate_factors(self.data)
        self.assertAlmostEqual(factors[1], (160 + 50) / 50)
        self.assertAlmostEqual(factors[-1], 1 / factors[1])
        self.assertAlmostEqual(factors[0], 1)
        self.data["period_no"] = 3
        with self.assertRaises(ValueError):
            estimate_factors(self.data)

    def test_signed_probability_and_clock_censoring(self):
        for clock, margin, expected in [(50, 1, 2/3), (50, -2, 1/3), (61, 1, .5), (8, 1, 0)]:
            key, pool = self.model.candidates(1, 4, clock, margin, "turnover")
            p, ft = self.model.predict(key, pool, clock, adjusted=True)
            self.assertAlmostEqual(p.sum(), 1.)
            self.assertAlmostEqual(ft, expected)
            self.assertAlmostEqual(p[15:].sum(), expected)
            if clock == 8:
                self.assertAlmostEqual(p[1], 2/3)

    def test_trader_weight_combines_with_context_without_changing_input(self):
        baseline = ContextModel(self.index, 1, 2, (), 1)
        args = (1, 4, 50, 1, "turnover")
        weights = {"ft": .5}
        expected = baseline.draw(random.Random(7), *baseline.candidates(*args), {})
        result = self.model.draw(random.Random(7), *self.model.candidates(*args), weights)
        self.assertEqual(result, expected)
        self.assertEqual(weights, {"ft": .5})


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

    def test_clock_and_start_features_remain_distinct_in_late_game(self):
        late = cell_key(4, 4, 1, "turnover")
        self.assertNotEqual(late, cell_key(4, 24, 1, "turnover"))
        self.assertNotEqual(late, cell_key(4, 4, 1, "made_free_throw"))
        self.assertNotEqual(late, cell_key(5, 4, 1, "turnover"))
        self.assertEqual(late, cell_key(4, 4, 2, "turnover"))

    def test_asymmetric_profiles_affect_draws_and_analytic_probabilities_equally(self):
        data = self.data.copy()
        data.loc[data.offense_team_id.eq(2) & data.offense_points.eq(3), "mass"] = .1
        index = ContextIndex(data)
        features = ("venue", "offense", "defense")
        model = ContextModel(index, 1, 2, features, 2)
        key, cells = model.candidates(1, 4, 50, 1, "turnover")
        ratio = index.ratios(features, 1, 2, True)
        self.assertGreater(ratio[17], ratio[0])
        expected = index.probabilities(key[2], 50, 2, ratio)
        self.assertAlmostEqual(expected.sum(), 1.)
        rng = random.Random(81)
        hits = sum(model.draw(rng, key, cells, {})[0]["offense_points"] == 3
                   for _ in range(20000))
        self.assertAlmostEqual(hits / 20000, expected[17], delta=.015)

    def test_zero_mass_neighbor_is_skipped_if_other_cells_support_adjustment(self):
        data = self.data.copy()
        data.loc[data.start_type.eq("turnover"), "fg3_attempts"] = 1
        model = ContextModel(ContextIndex(data), 1, 2, (), k=2)
        key, cells = model.candidates(1, 4, 50, 1, "turnover")
        row, support = model.draw(random.Random(9), key, cells, {"3pt": 0.})
        self.assertEqual(row["fg3_attempts"], 0)
        self.assertAlmostEqual(support, 80)

    def test_artifact_round_trip_and_checksum(self):
        lock = dict(version="context_knn_v2", selected=dict(k=1, features=["offense"]),
                    training_sha256="fixture", eligible_cells=len(self.index.cells))
        with tempfile.TemporaryDirectory() as folder:
            directory = Path(folder) / "model"
            export(self.index, lock, directory)
            model = ContextModel(load_index(directory, lock), 1, 2, ("venue", "offense", "defense"), 1)
            def draws(engine):
                rng = random.Random(231)
                key, pool = engine.candidates(1, 4, 20, 0, "made_free_throw")
                return [engine.draw(rng, key, pool, {"3pt": 1.5}) for _ in range(50)]
            self.assertEqual(draws(model), draws(self.model))
            with (directory / "pool.parquet").open("ab") as out:
                out.write(b"corrupt")
            with self.assertRaisesRegex(ValueError, "checksum"):
                load_index(directory, lock)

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
            self.assertEqual(reply["result"]["retrieval"], dict(
                start_type="turnover", groups=2, closest_type="turnover",
                matching_groups=1, historical_rows=320))
            json.dumps(reply, allow_nan=False)
            del request["weights"]
            service.send(None, None, dict(request, request_id="two"))
            service.coordinator.future.result(timeout=5)
            baseline = service.receive(None, None)["result"]
            self.assertNotIn("scenario", baseline)
            self.assertEqual(baseline["baseline"], reply["result"]["baseline"])
        finally:
            service.close()
