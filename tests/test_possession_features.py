import unittest
from types import SimpleNamespace

import numpy as np
import pandas as pd

from scripts.warehouse.possession_features import (FORM, in_bonus, parse_events,
                                                    possession_states, team_history, team_rows)
from scripts.simulation.feature_history import bin_values, fit_effects
from scripts.simulation.select_features import probabilities


def box(day, points=100):
    row = dict(game_date=f"2020-03-{day:02d}", game_id=str(day), season_id=21999,
               team_id_home=1, team_id_away=2, min=240)
    for side in ("home", "away"):
        for field, value in dict(pts=points, fga=90, fta=10, fg3a=30, dreb=40, oreb=10, tov=10).items():
            row[f"{field}_{side}"] = value
    return row


def event(clock, number, kind=6, action=1, team="2.0"):
    return SimpleNamespace(period=1, eventnum=number, eventmsgtype=kind, eventmsgactiontype=action,
                           pctimestring=clock, player1_team_id=team, homedescription=None,
                           visitordescription=None)


class FeatureEngineeringTests(unittest.TestCase):
    def test_no_same_game_or_future_stats_and_separate_windows(self):
        def features(last_score):
            inputs = [next(team_rows(box(i, last_score if i == 7 else i * 10))) for i in range(1, 8)]
            return list(team_history((inputs[0][0], [row for _, row in reversed(inputs)])))
        first = features(20)
        self.assertEqual(first, features(150))
        self.assertTrue(all(value is None for value in first[0][8:]))
        self.assertEqual(first[-1][4:8], ("2020-03-06", 6, 0, 1))
        values = dict(zip(FORM, first[-1][8:]))
        self.assertAlmostEqual(values["off_rating_5"], 100 * 40 / 94.4)
        self.assertAlmostEqual(values["off_rating_season"], 100 * 35 / 94.4)
        self.assertAlmostEqual(values["orb_share_10"], .2)
        self.assertAlmostEqual(values["pace_20"], 94.4)

    def test_ambiguous_order_rejected(self):
        key, game = next(team_rows(box(1)))
        with self.assertRaises(ValueError):
            list(team_history((key, [game, game])))

    def test_foul_exclusions_and_late_quota(self):
        self.assertEqual([in_bonus(p, c, n, late) for p, c, n, late in
                          [(4, 121, 3, 0), (4, 120, 3, 1), (5, 210, 3, 0),
                           (3, 300, 4, 0), (3, 100, 1, 0)]], [0, 1, 1, 1, 0])
        _, actions = parse_events([event("1:30", i, action=a)
                                   for i, a in enumerate((1, 2, 4, 10, 11, 16, 26, 28, 31))])
        self.assertEqual(len(actions), 4)
        with self.assertRaises(ValueError):
            parse_events([event("0:15", 20, action=999)])

    def test_clock_boundary_snapshot_precedes_same_second_timeout(self):
        game = SimpleNamespace(game_id="abc", season_id=22020, possessions=3,
                               home_team_id=1, away_team_id=2)
        facts = [SimpleNamespace(period_no=1, start_event=start, end_event=end, offense_team_id=team,
                                 start_type=kind, end_type="made_shot", start_seconds_remaining=clock,
                                 duration_seconds=elapsed)
                 for start, end, team, kind, clock, elapsed in [
                     (1, 5, 1, "period_start", 720, 10), (5, 7, 2, "made_shot", 710, 10),
                     (7, 9, 1, "made_shot", 700, 700)]]
        foul = event("11:52", 4)
        timeout = event("11:50", 6, kind=9)
        a, b, c = possession_states(game, facts[::-1], [timeout, foul, foul])
        self.assertEqual((a[5], a[14], b[7]), (0, [8], 1))
        self.assertEqual((a[10], b[10], c[10]), (0, 0, 1))
        self.assertEqual(c[11], [10, 10])
        with self.assertRaises(ValueError):
            list(possession_states(game, facts, [foul, event("11:52", 4, action=2)]))

    def test_missing_features_neutral_and_censoring_after_tilt(self):
        self.assertEqual(bin_values(np.array([np.nan, 8., 14., 20.]), [10, 16]).tolist(), [-1, 0, 1, 2])
        full = np.array([[2., 0., 2.]])
        lost = np.array([[0., 0., 1.]])
        actual = probabilities(full, lost, [1], np.array([[1., 1., 2.]]))
        np.testing.assert_allclose(actual, [[1/3, 1/3, 1/3]])

    def test_cell_conditional_profile_does_not_duplicate_the_start_effect(self):
        rows = pd.DataFrame(dict(period_no=[4]*100, start_seconds_remaining=[10]*100,
                                 start_margin_offense=[2]*100, start_type=["turnover"]*50+["made_shot"]*50,
                                 offense_points=[3]*50+[0]*50, duration_seconds=[3]*100, mass=[1.]*100))
        profiles = fit_effects(rows, {"candidate": np.repeat([0, 1], 50)})
        for ratio in profiles["candidate"].values():
            np.testing.assert_allclose(ratio, 1.)
