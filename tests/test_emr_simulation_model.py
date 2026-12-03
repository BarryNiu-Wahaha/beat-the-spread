"""Small Spark fixtures for the full-history simulation model builder."""

from datetime import date
import os
import shutil
import unittest

from pyspark.sql import SparkSession

from scripts.simulation.build_emr_simulation_model import aggregate_pools, prepare_historical_rows


class ModelBuilderTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if not os.environ.get("JAVA_HOME") and not shutil.which("java"):
            raise unittest.SkipTest("Local Spark fixture requires Java")
        cls.spark = (SparkSession.builder.master("local[2]")
                     .appName("simulation-model-tests")
                     .config("spark.ui.enabled", "false").getOrCreate())

    @classmethod
    def tearDownClass(cls):
        cls.spark.stop()

    def frames(self):
        games = self.spark.createDataFrame([
            ("target", date(2023, 4, 9), 1, 2),
            ("accepted", date(2023, 4, 8), 1, 3),
            ("partial", date(2023, 4, 7), 4, 5),
            ("same_day", date(2023, 4, 9), 1, 3),
        ], "game_id string, game_date date, home_team_id long, away_team_id long")
        audits = self.spark.createDataFrame([
            ("target", "accepted"), ("accepted", "accepted"),
            ("partial", "partial"), ("same_day", "accepted"),
        ], "game_id string, status string")
        facts = self.spark.createDataFrame([
            ("accepted", 1, 1, 2, 1, 700, 0, "period_start", "made_shot", 2, 10, 1, 0, 0, 0),
            ("partial", 1, 1, 2, 4, 700, 0, "period_start", "made_shot", 2, 10, 1, 0, 0, 0),
            ("partial", 1, 3, 2, 4, 680, 0, "made_shot", "turnover", 0, 5, 0, 0, 0, 1),
            ("same_day", 1, 1, 2, 1, 700, 0, "period_start", "made_shot", 2, 10, 1, 0, 0, 0),
        ], "game_id string, period_no int, start_event int, end_event int, "
           "offense_team_id long, start_seconds_remaining int, start_margin_offense int, "
           "start_type string, end_type string, offense_points int, duration_seconds int, "
           "fg2_attempts int, fg3_attempts int, offensive_ft_attempts int, turnovers int")
        return games, audits, facts

    def test_accepted_and_partial_rows_use_all_valid_pregame_history(self):
        games, audits, facts = self.frames()
        rows = prepare_historical_rows(games, audits, facts, "target")
        found = rows.select("game_id", "base_weight").collect()
        self.assertEqual(len(found), 2)
        self.assertEqual({row.game_id for row in found}, {"accepted", "partial"})
        weights = {row.game_id: row.base_weight for row in found}
        self.assertGreater(weights["accepted"], weights["partial"])

    def test_aggregation_preserves_weighted_joint_outcomes(self):
        games, audits, facts = self.frames()
        rows = prepare_historical_rows(games, audits, facts, "target")
        pools = aggregate_pools(rows)
        overall = pools.where("group_type = 'all'").collect()
        self.assertEqual(len(overall), 1)
        self.assertEqual(overall[0].sample_count, 2)
        self.assertAlmostEqual(overall[0].base_mass,
                               sum(row.base_weight for row in rows.select("base_weight").collect()))
        self.assertGreater(overall[0].base_mass_sq, 0)
        self.assertEqual(overall[0].offense_points, 2)
        self.assertEqual(overall[0].duration_seconds, 10)


if __name__ == "__main__":
    unittest.main()
