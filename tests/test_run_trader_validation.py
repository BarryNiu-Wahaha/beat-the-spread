"""Submission safety and forecast orchestration, without AWS or Java."""

import importlib.util
from pathlib import Path
import tempfile
import unittest

from scripts.simulation import trader_value as value
from scripts.simulation import run_trader_validation as launch
from test_trader_value import replay_fixture


class LaunchTests(unittest.TestCase):
    def test_dry_plan_has_finite_job_and_separate_output(self):
        plan = launch.submission_plan(value.default_config(), "fixture-run")
        args = plan["step"]["HadoopJarStep"]["Args"]
        self.assertIn("spark-submit", args)
        self.assertIn(plan["jobs"] + "/emr_trader_validation.py", args)
        self.assertNotIn("--s3-bridge", args)
        self.assertEqual(plan["step"]["ActionOnFailure"], "CONTINUE")
        self.assertTrue(plan["output"].startswith(launch.OUTPUT_ROOT + "/fixture-run"))
        self.assertEqual(plan["forecasts"], 150)
        self.assertEqual(plan["full_paths"], 150000)

    def test_dry_run_does_not_require_aws_or_write_receipt(self):
        with tempfile.TemporaryDirectory() as temp:
            destination = Path(temp) / "not-created.json"
            plan = launch.main(["--run-id", "offline-test", "--receipt", str(destination)])
            self.assertFalse(destination.exists())
            self.assertEqual(plan["cloud_action"], "none; add --submit and --cluster-id to execute")

    def test_invalid_run_id_cannot_escape_run_prefix(self):
        for name in ("../warehouse", "", "a/b", "a b"):
            with self.assertRaises(ValueError):
                launch.submission_plan(value.default_config(), name)

    def test_refuses_any_active_step_including_permanent_monitor(self):
        class Emr:
            def list_steps(self, **kwargs):
                return {"Steps": [dict(Id="s-monitor", Name="GameMonitor500")]}
        with self.assertRaisesRegex(RuntimeError, "s-monitor"):
            launch.require_idle_steps(Emr(), "j-fixture")

    def test_active_steps_are_paginated(self):
        class Emr:
            def list_steps(self, **kwargs):
                if "Marker" not in kwargs:
                    return {"Steps": [], "Marker": "next"}
                return {"Steps": [dict(Id="s-next", Name="other")]}
        with self.assertRaisesRegex(RuntimeError, "s-next"):
            launch.require_idle_steps(Emr(), "j-fixture")

    def test_three_forecasts_per_start_with_matched_seed_and_ten_horizon(self):
        game, rows = replay_fixture()
        calls = []

        def forecast(state, weights, seed):
            calls.append((state, weights, seed))
            return dict(win_prob_home=.5, margin_mean=0, total_mean=300,
                        sampled_rates={"3pt": .1, "2pt": .5, "turnover": .1, "ft": .1},
                        sampled_mean_duration=12)

        evidence = value.evaluate_game(game, rows, 200, value.default_config(), forecast)
        self.assertEqual(len(evidence), 10)
        self.assertEqual(len(calls), 30)
        self.assertEqual(evidence[4]["direction"], 1)
        for index in range(0, 30, 3):
            self.assertEqual(len({call[2] for call in calls[index:index + 3]}), 1)
            self.assertEqual(calls[index][1], {})
            self.assertAlmostEqual(next(iter(calls[index + 1][1].values())), 1.2)
            self.assertAlmostEqual(next(iter(calls[index + 2][1].values())), 1 / 1.2)

    def test_batch_driver_import_does_not_require_pyspark(self):
        path = Path(__file__).resolve().parents[1] / "scripts/simulation/emr_trader_validation.py"
        spec = importlib.util.spec_from_file_location("batch_under_test", path)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        self.assertTrue(callable(module.run_experiment))


if __name__ == "__main__":
    unittest.main()
