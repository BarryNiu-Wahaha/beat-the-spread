from types import SimpleNamespace
import unittest

import numpy as np
import pandas as pd

from scripts.simulation.audit_roster_results import batch_comparison, losses
from scripts.simulation.audit_team_update import controls
from scripts.simulation.evaluate_roster import path_summary
from scripts.simulation.roster_checkpoints import query_state
from scripts.simulation.roster_history import BINS, state_levels, team_adjustments
from scripts.simulation.roster_model import RosterModel, SELECTED
from scripts.simulation.select_roster_features import factors_by_level


class TestRosterForecast(unittest.TestCase):
    def test_league_control_freezes_every_team_on_the_same_date(self):
        def game(gid, day, home, away):
            return [dict(game_id=gid, game_date=pd.Timestamp(2020, 1, day),
                         home_team_id=home, away_team_id=away, offense_team_id=t,
                         offense_points=2, duration_seconds=5,
                         end_type="made_shot", start_event=1, end_event=2)
                    for t in (home, away)]
        index = SimpleNamespace(codes=np.arange(BINS), mass=np.ones(BINS), profiles={})
        games = pd.DataFrame(game("a", 1, 1, 2) + game("b", 2, 3, 4) + game("c", 2, 1, 2)
                             + game("d", 3, 1, 2))

        def measure():
            actual = team_adjustments(games.iloc[:0], games, index, {}, ["update"])["update"]
            return controls(games, index, actual)["pooled"]

        before = measure()
        games.loc[games.game_id.eq("b"), "offense_points"] = 0
        after = measure()
        np.testing.assert_array_equal(before["c", 1], after["c", 1])
        self.assertFalse(np.array_equal(before["d", 1], after["d", 1]))

    def test_points_time_and_joint_scores_use_distinct_axes(self):
        # Code 11 = two points in time bin 1. One prediction misses only
        # the time, one misses only the points, and one gets both right.
        scores = losses(np.eye(25)[[12, 16, 11]], np.array([11, 11, 11]))
        np.testing.assert_array_equal(scores["joint"], [2., 2., 0.])
        np.testing.assert_array_equal(scores["points"], [0., 2., 0.])
        np.testing.assert_array_equal(scores["duration"], [2., 0., 0.])

    def test_mismatched_path_queries_cannot_be_compared(self):
        panel = pd.DataFrame(dict(game_id=["a"] * 3, checkpoint=["q1_open"] * 3,
                                  engine=["v3", "team", "selected"], paths=[250] * 3, seq=[1, 1, 2]))
        with self.assertRaisesRegex(ValueError, "Unpaired"):
            path_summary(panel)

    def test_disjoint_path_batches_preserve_game_pairing(self):
        # Panel means coincide, even though both games have simulation noise.
        comparison = batch_comparison([[1., 3.], [0., 4.], [2., 2.]])
        self.assertEqual(comparison["by_batch"], [2., 2., 2.])
        self.assertAlmostEqual(comparison["single_batch_mc_se"], np.sqrt(2) / 2)
        self.assertEqual(comparison["average"], [2., 1., 3.])
        with self.assertRaises(ValueError):
            batch_comparison([[1., 3.]])

    def test_only_earlier_games_update_matchup(self):
        def game(number, points):
            return [dict(game_id=str(number), game_date=pd.Timestamp(2020, 1, number),
                         home_team_id=1, away_team_id=2, offense_team_id=t, offense_points=points,
                         duration_seconds=5, end_type="made_shot", start_event=1, end_event=2)
                    for t in (1, 2)]
        history = pd.DataFrame(game(1, 2))
        games = pd.DataFrame(game(2, 0) + game(3, 1))
        index = SimpleNamespace(codes=np.arange(BINS), mass=np.ones(BINS), profiles={})
        def compute(panel):
            return team_adjustments(history, panel, index, {}, ["update"])["update"]
        before = compute(games)
        np.testing.assert_allclose(before["2", 1], 1)
        games.loc[games.game_id.eq("3"), "offense_points"] = 3
        future = compute(games)
        for pair in before:
            np.testing.assert_array_equal(before[pair], future[pair])
        games.loc[games.game_id.eq("2"), "offense_points"] = 2
        after = compute(games)
        self.assertFalse(np.array_equal(after["3", 1], before["3", 1]))
        np.testing.assert_array_equal(after["2", 1], before["2", 1])

    def test_new_clock_unknown_and_tie(self):
        self.assertEqual(state_levels(2, 720, 2, 41, -1)[1], -1)
        self.assertEqual(state_levels(4, 43, 0, 193, 9)[3], 1)
        self.assertEqual(state_levels(4, 43, 5, 193, 9)[3], 2)
        self.assertEqual(state_levels(4, 43, -9, 193, 9)[3], -1)
        lookup = factors_by_level({0: np.full(BINS, 1.5)}, np.array([-1, 0, 1]))
        np.testing.assert_allclose(lookup[[0, 2]], 1.)
        np.testing.assert_allclose(lookup[1], 1.5)

    def test_clock_and_technical_points_respect_boundary(self):
        row = SimpleNamespace(home_team_id=1, away_team_id=2, home_before_period=11,
                              away_before_period=12, period_no=2, start_type="made_shot", seq=8,
                              offense_team_id=2, start_event=20, start_seconds_remaining=380,
                              start_margin_offense=0, previous_seconds=12, leader_on=np.nan)
        game = pd.DataFrame(dict(period_no=[2, 2], seq=[7, 8], offense_points=[2, 3],
                                 offense_team_id=[1, 2]))
        result = query_state(row, game, [(380, 19, 2, 1), (380, 21, 2, 1), (300, 18, 2, 1)])
        self.assertEqual((result["home_score"], result["away_score"]), (13, 13))
        self.assertEqual(result["leader_on"], -1)
        self.assertIsNone(query_state(row, game, []))

    def test_lineup_is_first_draw_only_and_new_period_clears_flags(self):
        class TinyIndex:
            def ratios(self, *args):
                return np.ones(BINS)

            def nearest(self, *args):
                return []
        effects = {name: {} for name in SELECTED}
        effects["leader_on"] = {1: np.full(BINS, 1.2)}
        rules = {"ft": {0: 1., 1: 1., -1: 1.}, "timeout": {0: np.ones(BINS), 1: np.full(BINS, 1.1)}}
        model = RosterModel(TinyIndex(), 1, 2, rules, {1: 1., 2: 1.}, effects)
        state = dict(period=1, previous_seconds=12, after_timeout=1, leader_on=1)
        model.reset(state)
        key, pool = model.candidates(1, 1, 100, 2, "made_shot")
        np.testing.assert_allclose(model.active.ratios[1], 1.32)
        model.active.draw = lambda *args: (dict(timeout_during=1, duration_seconds=10), 55.)
        model.draw(None, key, pool, {})
        self.assertEqual((model.leader, model.previous), (-1, 10))
        model.candidates(2, 1, 90, -2, "made_shot")
        np.testing.assert_allclose(model.active.ratios[2], 1.1)
        model.candidates(2, 2, 720, -2, "period_start")
        self.assertEqual((model.flag, model.previous), (0, -1))
        model.reset(state)
        self.assertEqual((model.leader, model.flag, model.previous), (1, 1, 12))


if __name__ == "__main__":
    unittest.main()
