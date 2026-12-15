import unittest
from unittest.mock import patch

import pandas as pd

from scripts.simulation.context_knn import ContextIndex
from scripts.simulation.emr_simulation_engine import run_paths
from scripts.simulation.endgame_context import EndgameModel
from scripts.simulation.turnover_context import STEAL, UNMARKED, mark_turnovers


class TurnoverBoundaryTests(unittest.TestCase):
    def setUp(self):
        game = dict(game_id="g", period_no=1)
        common = dict(**game, home_team_id=1, start_type="turnover", duration_seconds=5)
        self.rows = pd.DataFrame([
            dict(**common, start_seconds_remaining=30, offense_team_id=1, defense_team_id=2,
                 start_event=10, end_event=20, end_type="turnover"),
            dict(**common, start_seconds_remaining=25, offense_team_id=2, defense_team_id=1,
                 start_event=20, end_event=30, end_type="made_shot"),
        ], index=[13, 20])
        turnover = dict(**game, eventmsgtype=5, neutraldescription=None)
        self.events = pd.DataFrame([
            dict(**turnover, eventnum=10, pctimestring="0:30", player1_team_id="2.0",
                 homedescription="Player STEAL (1 STL)", visitordescription="Bad Pass Turnover"),
            dict(**turnover, eventnum=20, pctimestring="0:25", player1_team_id=None,
                 homedescription="Team Turnover: Shot Clock", visitordescription=None),
        ])

    def test_identical_copies_and_team_turnover_join_once_at_both_boundaries(self):
        duplicates = pd.concat([self.events.iloc[::-1], self.events.iloc[[0]]])
        result, audit = mark_turnovers(self.rows, duplicates, training=True)
        self.assertEqual(audit["exact_copies_removed"], 1)
        self.assertEqual(audit["start"], dict(matched=2, team_fallback=1, steal_credit=1))
        self.assertEqual(result.start_type.tolist(), [STEAL, UNMARKED])
        self.assertEqual(result.end_type.tolist(), [UNMARKED, "made_shot"])
        self.assertEqual(self.rows.start_type.tolist(), ["turnover", "turnover"])

    def test_observed_start_needs_no_future_event(self):
        result, audit = mark_turnovers(self.rows.iloc[:1], self.events.iloc[:1], training=False)
        self.assertEqual(result.loc[13, "start_type"], STEAL)
        self.assertEqual(result.loc[13, "end_type"], "turnover")
        self.assertNotIn("end", audit)

    def test_reject_conflicts_missing_events_and_disagreements(self):
        conflict = pd.concat([self.events, self.events.iloc[:1].assign(pctimestring="0:31")])
        for bad in (conflict, self.events.iloc[:1], self.events.assign(pctimestring="0:20"),
                    self.events.assign(player1_team_id="1.0"),
                    self.events.assign(visitordescription="Player STEAL")):
            with self.subTest(source=bad), self.assertRaises(ValueError):
                mark_turnovers(self.rows, bad, training=True)

    def test_simulated_steal_passes_credit_and_reverses_margin_to_next_offense(self):
        common = dict(period_no=4, mass=1., fg2_attempts=0, fg3_attempts=0)
        loss = dict(**common, start_seconds_remaining=7, start_margin_offense=-1,
                    offense_team_id=1, defense_team_id=2, is_home_offense=True, start_type="made_shot",
                    duration_seconds=2, turnovers=1, offensive_ft_attempts=0, offense_points=0,
                    end_type=STEAL)
        scores = dict(**common, start_seconds_remaining=5, start_margin_offense=1,
                      offense_team_id=2, defense_team_id=1, is_home_offense=False, start_type=STEAL,
                      duration_seconds=5, turnovers=0, offensive_ft_attempts=2, offense_points=2,
                      end_type="made_free_throw")
        index = ContextIndex(pd.DataFrame([loss, scores] * 40))
        engine = EndgameModel(index, 1, 2, (), 1, {-1: .5, 0: 1., 1: 2.})
        state = dict(home_team_id=1, away_team_id=2, home_score=99, away_score=100,
                     period=4, clock=7, offense_team_id=1, start_type="made_shot")
        with patch.object(engine, "draw", wraps=engine.draw) as draws:
            path, = run_paths(engine, state, {}, 1, "example", [0])
        first, second = [call.args[1] for call in draws.call_args_list]
        self.assertEqual((first[1], first[-1]), (1, .5))
        self.assertEqual((second[1], second[2][-1], second[-1]), (2, STEAL, 2.))
        self.assertEqual((path["margin"], path["total"]), (-3, 201))
