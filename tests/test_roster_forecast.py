from types import SimpleNamespace
import unittest

import numpy as np
import pandas as pd

from scripts.simulation.roster_checkpoints import query_state
from scripts.simulation.roster_history import BINS, state_levels, team_adjustments
from scripts.simulation.roster_model import RosterModel, SELECTED
from scripts.simulation.select_roster_features import factors_by_level


class TestRosterForecast(unittest.TestCase):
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
