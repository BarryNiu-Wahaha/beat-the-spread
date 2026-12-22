"""Synthetic ordering checks for the local player extracts."""
from types import SimpleNamespace as Row
import unittest

import numpy as np
import pandas as pd

from scripts.warehouse.prepare_roster_inputs import five_features, overlap, team_history
from scripts.warehouse.rotation_features import Rotation, track_game


def event(number, player, kind=1, incoming=0, clock="10:00"):
    return Row(period=1, eventnum=number, player=player, team=100, kind=kind, clock=clock,
               team2=100, player2=incoming, team3=0, player3=0)


def start(number, period=1):
    return Row(period_no=period, start_event=number, start_type="made_shot", start_seconds_remaining=600)


class TestRotation(unittest.TestCase):
    def test_tied_shot_leaders_and_missing_lineups(self):
        profile = dict(shot={1: .4, 2: .4, 3: .2}, minutes={}, top=.4)
        self.assertEqual(five_features((2, 3, 4, 5, 6), profile)[2], 1.)
        self.assertEqual(five_features((3, 4, 5, 6, 7), profile)[2], 0.)
        self.assertTrue(np.isnan(five_features((), profile)[2]))
        self.assertTrue(np.isnan(five_features((1, 3, 4, 5, 6), profile)[1]))
        with self.assertRaises(ValueError):
            five_features((1, 2, 3, 4, 4), profile)

    def test_only_known_players_at_the_boundary(self):
        plays = [event(i, i) for i in range(1, 6)]
        plays.append(event(6, 1, 8, 6))
        live, shots, minutes, _ = track_game((100, 200), plays, [start(4), start(5), start(6), start(8, 2)])
        self.assertEqual(live[1, 4][100], ())
        self.assertEqual(live[1, 5][100], (1, 2, 3, 4, 5))
        self.assertEqual(live[1, 6][100], (2, 3, 4, 5, 6))
        self.assertEqual(live[2, 8][100], ())
        self.assertEqual(sum(shots[100].values()), 5)
        self.assertEqual(minutes[100][1], 120)
        self.assertEqual(minutes[100][6], 600)
        self.assertEqual(sum(minutes[100].values()), 3600)

    def test_future_disagreement_cannot_change_earlier_snapshot(self):
        plays = [event(i, i) for i in range(1, 6)]
        before, *_ = track_game((100, 200), plays, [start(5)])
        after, _, _, errors = track_game((100, 200), plays + [event(8, 9)], [start(5), start(8)])
        self.assertEqual(before[1, 5], after[1, 5])
        self.assertEqual(after[1, 8][100], ())
        self.assertTrue(errors[100])

    def test_reentry_and_overtime_minutes(self):
        r = Rotation(300)
        for p in range(1, 6):
            r.observe(p)
        r.substitute(250, 2, 8)
        r.substitute(60, 8, 2)
        times = r.completed_seconds()
        self.assertEqual(times[2], 110)
        self.assertEqual(times[8], 190)
        self.assertEqual(sum(times.values()), 1500)

    def test_invalid_exit_and_missing_starters_are_unknown(self):
        r = Rotation(720)
        r.substitute(650, 1, 2)
        self.assertIsNone(r.completed_seconds())
        r.observe(1)
        self.assertEqual(r.error, "reappeared_without_sub")
        self.assertEqual(r.known_five(), ())

    def test_team_features_exclude_todays_shots_and_season_boundaries(self):
        games = [dict(game_id=str(i), game_date=f"2021-01-0{i}", season_id=22020,
                      team_id=1, shots_ok=True, minutes_ok=False, shot_ids=[i], attempts=[10],
                      minute_ids=[], seconds=[]) for i in range(1, 6)]
        games[-1].update(game_date="2021-10-10", season_id=22021)
        base = team_history(pd.DataFrame(games))
        self.assertEqual(set(base["4", 1]["shot"]), {1, 2, 3})
        self.assertEqual(base["5", 1]["shot"], {})
        self.assertTrue(np.isnan(base["5", 1]["continuity"]))
        games[3].update(attempts=[200], shot_ids=[90])
        changed = team_history(pd.DataFrame(games))
        self.assertEqual(changed["4", 1]["shot"], base["4", 1]["shot"])
        self.assertTrue(np.isnan(five_features((), base["4", 1])[0]))
        self.assertAlmostEqual(overlap({1: .7, 2: .3}, {1: .5, 3: .5}), .5)
        self.assertTrue(np.isnan(overlap({}, {1: 1.})))


if __name__ == "__main__":
    unittest.main()
