import random
import unittest

from scripts.simulation.knn_state_model import KnnStateModel
from tests.test_emr_simulation_engine import pool_row


class HistoricalStateTests(unittest.TestCase):
    def test_scaling_uses_possession_counts_and_separate_team_periods(self):
        rows = [pool_row("team",1,4,0,0,"period_start",count=30),
                pool_row("team",1,4,2,0,"period_start",count=90),
                pool_row("team",2,4,4,2,"period_start",count=300),
                pool_row("all",count=420)]
        model = KnnStateModel(rows,k=1,standardize=True)
        ts, ms = model.scales[1,4]
        self.assertAlmostEqual(ts, .75**.5)
        self.assertEqual(ms, 1.0)
        _, cells = model.candidates(1,4,360,1,"period_start")
        self.assertEqual(len(cells),1)
        self.assertEqual(cells[0][0][3],2)

    def test_neighbor_ranking_support_and_weighted_mass(self):
        rows = [pool_row("team", 1, 4, t, 0, "period_start", count=50)
                for t in range(4)]
        rows[1]["fg3_attempts"] = 1
        rows.extend([pool_row("team", 2, 4, 0, 0, "period_start", count=80),
                     pool_row("all", count=100)])
        model = KnnStateModel(rows)
        key, cells = model.candidates(1, 4, 8, 1, "period_start")
        self.assertEqual([cell[3] for cell, _ in cells], [0, 1, 2])
        self.assertEqual([w for _, w in cells], [1, .5, .2])
        self.assertTrue(all(cell[1] == 1 for cell, _ in cells))
        model.draw(random.Random(1), key, cells, {"3pt": 2})
        cumulative, total, _ = model.cache[key, (("3pt", 2),)]
        self.assertAlmostEqual(cumulative[0], cumulative[1] - cumulative[0])
        self.assertAlmostEqual(total, cumulative[0] * 2.2)
        self.assertEqual(model.candidates(3, 4, 8, 1, "period_start")[0], ("all",))
