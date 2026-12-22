"""Small offline invariance checks for v5."""
import unittest

import numpy as np
import pandas as pd

from scripts.simulation.calibration_replay import pace_proxy
from scripts.simulation.calibration_scores import contrast, four_arm_trial, score
from scripts.simulation.evaluate_context import crps
from scripts.simulation.path_calibration import (EDGES, fit_map, path_weights, rank_factors,
                                                 rank_mass, score_paths)
from scripts.warehouse.prepare_calibration import PLAN


DRAWS = np.array([[-3, 191], [-3, 195], [2, 200], [6, 198], [8, 200]])


def cases():
    return [dict(game_id=g, checkpoint=c, paths=DRAWS.copy(), actual=[2, 198], arm="A", seq=i)
            for g in ("1", "2") for i, c in enumerate(PLAN["checkpoints"])]


class TestCalibration(unittest.TestCase):
    def test_rank_mass_spreads_ties_and_retains_extremes(self):
        draws = np.array([5, 5, 5, 5])
        np.testing.assert_allclose(rank_mass(draws, 5), np.diff(EDGES))
        self.assertEqual(rank_mass(draws, 4)[0], 1.)
        self.assertEqual(rank_mass(draws, 6)[-1], 1.)
        self.assertEqual(rank_mass(np.array([0, 2]), 1).sum(), 1.)

    def test_identity_mapping_and_tie_invariance(self):
        legacy = path_weights(DRAWS, "q1_open")
        mapped = path_weights(DRAWS, "q1_open", {"all": {"total": EDGES, "margin": EDGES}})
        np.testing.assert_allclose(mapped, legacy)
        factors = rank_factors(DRAWS[:, 0], EDGES ** 2)
        self.assertEqual(factors[0], factors[1])
        self.assertAlmostEqual(factors.mean(), 1.)
        np.testing.assert_allclose(factors[::-1], rank_factors(DRAWS[::-1, 0], EDGES ** 2))

    def test_weighted_crps_matches_quadratic_definition_and_uniform_baseline(self):
        weights = np.array([.01, .15, .25, .5, .09])
        scores = score_paths(DRAWS, [2, 198], weights)
        uniform = score_paths(DRAWS, [2, 198], np.full(5, .2))
        for i, name, actual in ((0, "margin", 2), (1, "total", 198)):
            x = DRAWS[:, i]
            pairwise = np.abs(x[:, None] - x[None, :])
            expected = np.abs(x - actual).dot(weights) - weights @ pairwise @ weights / 2
            self.assertAlmostEqual(scores[name + "_crps"], expected)
            self.assertAlmostEqual(uniform[name + "_crps"], crps(x, actual))
        self.assertAlmostEqual(scores["win_prob"], .84)
        self.assertAlmostEqual(scores["brier"], .16**2)

    def test_methods_preserve_pairing_and_are_fitted_only_on_baselines(self):
        fit = cases()
        for name in PLAN["candidates"]:
            mapping = fit_map(fit, name)
            w = path_weights(DRAWS, "q1_open", mapping)
            self.assertTrue(np.all(w > 0))
            self.assertAlmostEqual(w.sum(), 1.)
            if name.endswith("total"):
                self.assertEqual(w[2], w[4])
            if "symmetric" in name:
                for table in mapping.values():
                    for cdf in table.values():
                        np.testing.assert_allclose(np.diff(cdf), np.diff(cdf)[::-1])
        with self.assertRaises(ValueError):
            fit_map(fit[1:], PLAN["candidates"][0])
        fit[0]["arm"] = "C"
        with self.assertRaises(ValueError):
            fit_map(fit, PLAN["candidates"][0])

    def test_passes_are_exact_and_unmatched_decisions_fail(self):
        base = cases()[2::4]
        test = cases()[2::4]
        mapping = fit_map(cases(), PLAN["candidates"][0])
        report = four_arm_trial(base, test, [False, False], mapping)
        self.assertEqual(report["passes"], 2)
        for contrast_name in ("D_minus_B", "C_minus_A"):
            self.assertEqual(report["differences"][contrast_name]["joint_crps"], [0., 0., 0.])
        test[0]["paths"][0, 1] += 2
        with self.assertRaises(ValueError):
            four_arm_trial(base, test, [False, False], mapping)
        with self.assertRaises(ValueError):
            four_arm_trial(base, test, [], mapping)
        with self.assertRaises(ValueError):
            contrast(score(cases()), score(cases()[1:]))

    def test_mechanical_rule_never_reads_the_second_half(self):
        frame = pd.DataFrame(dict(period_no=2, offense_team_id=4, duration_seconds=[14]*10 + [12]*10))
        self.assertEqual(pace_proxy(frame, 4), 1.2)
        self.assertEqual(pace_proxy(frame.iloc[::-1], 4), 1 / 1.2)
        self.assertEqual(pace_proxy(frame.iloc[1:], 4), 1.)
        self.assertEqual(pace_proxy(frame, 5), 1.)
        frame.loc[19, "period_no"] = 3
        with self.assertRaises(ValueError):
            pace_proxy(frame, 4)


if __name__ == "__main__":
    unittest.main()
