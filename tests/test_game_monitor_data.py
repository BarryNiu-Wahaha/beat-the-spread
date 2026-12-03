"""Behavioral checks for the read-only game monitor snapshot."""

from datetime import date
from pathlib import Path
import tempfile
import unittest

import pyarrow as pa
import pyarrow.parquet as pq

from scripts.game_monitor.prepare_game_monitor import (historical_game_weight,
    load_replay_snapshot, load_snapshot, prepare_replay_snapshot, prepare_snapshot)


class SnapshotTests(unittest.TestCase):
    def test_historical_game_weight_uses_only_prior_date_and_teams(self):
        target = dict(game_date=date(2023, 4, 9), home_team_id=1, away_team_id=2)
        recent_same_team = dict(game_date=date(2023, 4, 8), home_team_id=1, away_team_id=3)
        recent_other = dict(game_date=date(2023, 4, 8), home_team_id=3, away_team_id=4)
        older_other = dict(game_date=date(2020, 4, 8), home_team_id=3, away_team_id=4)
        self.assertGreater(historical_game_weight(target, recent_same_team),
                           historical_game_weight(target, recent_other))
        self.assertGreater(historical_game_weight(target, recent_other),
                           historical_game_weight(target, older_other))
        with self.assertRaisesRegex(ValueError, "predate"):
            historical_game_weight(target, {**recent_other, "game_date": target["game_date"]})
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.source = self.root / "warehouse"
        for name in ("dim_game", "dim_team", "game_audit", "fact_possession"):
            (self.source / name).mkdir(parents=True)
        games = [
            dict(game_id="target", game_date=date(2023, 4, 9), season_id=22022,
                 home_team_id=1, away_team_id=2, home_final=2, away_final=1),
            dict(game_id="past", game_date=date(2023, 4, 8), season_id=22022,
                 home_team_id=3, away_team_id=4, home_final=2, away_final=0),
            dict(game_id="same_day", game_date=date(2023, 4, 9), season_id=22022,
                 home_team_id=3, away_team_id=4, home_final=0, away_final=0),
            dict(game_id="past_bad", game_date=date(2023, 4, 7), season_id=22022,
                 home_team_id=3, away_team_id=4, home_final=0, away_final=0),
        ]
        audit = [dict(game_id=g["game_id"], season_id=22022, status="accepted",
                      possessions=2 if g["game_id"] == "target" else 1) for g in games]
        teams = [dict(team_id=i, abbreviation=str(i), full_name=f"Team {i}") for i in range(1, 5)]
        facts = [
            self.fact("target", 1, 1, 1, 2, 3, 710, 10),
            self.fact("target", 1, 2, 2, 1, 2, 700, 20),
            self.fact("past", 1, 1, 3, 2, 2, 720, 12),
            self.fact("same_day", 1, 1, 3, 0, 0, 720, 8),
            {**self.fact("past_bad", 1, 1, 3, 0, 0, 720, 0), "end_event": 0},
        ]
        for name, rows in (("dim_game", games), ("dim_team", teams),
                           ("game_audit", audit), ("fact_possession", facts)):
            pq.write_table(pa.Table.from_pylist(rows), self.source / name / "part.parquet")

    def tearDown(self):
        self.temp.cleanup()

    @staticmethod
    def fact(game_id, period, event, team, points, duration, clock, fg3):
        return dict(game_id=game_id, period_no=period, start_event=event,
                    end_event=event + 1, offense_team_id=team,
                    start_seconds_remaining=clock, start_margin_offense=0,
                    start_type="period_start" if event == 1 else "made_shot",
                    end_type="made_shot", offense_points=points,
                    duration_seconds=duration, fg2_attempts=0, fg3_attempts=fg3,
                    offensive_ft_attempts=0, turnovers=0, is_home_offense=team == 1,
                    rule_version="batch_v3", season_id=22022)

    def test_accepted_game_and_only_earlier_samples_are_saved(self):
        out = self.root / "cache"
        manifest = prepare_snapshot(str(self.source), out, "target")
        game, replay, samples = load_snapshot(out)
        self.assertEqual(manifest["replay_possessions"], 2)
        self.assertEqual((game["home_final"], game["away_final"]), (2, 1))
        self.assertEqual([r["start_event"] for r in replay], [1, 2])
        self.assertEqual([r["game_id"] for r in samples], ["past"])
        self.assertEqual(manifest["excluded_invalid_samples"], 1)
        self.assertGreater(samples[0]["base_weight"], 0)
        self.assertEqual(manifest["model_version"], "simpy_empirical_v2")

    def test_emr_replay_snapshot_contains_no_historical_sample_or_baseline(self):
        out = self.root / "replay_only"
        manifest = prepare_replay_snapshot(str(self.source), out, "target")
        game, replay = load_replay_snapshot(out)
        self.assertEqual(game["game_id"], "target")
        self.assertEqual(len(replay), 2)
        self.assertEqual(manifest["mode"], "emr_replay_only")
        self.assertFalse((out / "samples.parquet").exists())
        self.assertFalse((out / "baselines.json").exists())

    def test_rejected_game_blocks_replay(self):
        audit_path = self.source / "game_audit" / "part.parquet"
        rows = pq.read_table(audit_path).to_pylist()
        rows[0]["status"] = "partial"
        pq.write_table(pa.Table.from_pylist(rows), audit_path)
        with self.assertRaisesRegex(ValueError, "accepted"):
            prepare_snapshot(str(self.source), self.root / "cache", "target")

    def test_score_mismatch_blocks_replay(self):
        game_path = self.source / "dim_game" / "part.parquet"
        rows = pq.read_table(game_path).to_pylist()
        rows[0]["home_final"] = 9
        pq.write_table(pa.Table.from_pylist(rows), game_path)
        with self.assertRaisesRegex(ValueError, "score"):
            prepare_snapshot(str(self.source), self.root / "cache", "target")

    def test_backwards_event_boundary_blocks_replay(self):
        fact_path = self.source / "fact_possession" / "part.parquet"
        rows = pq.read_table(fact_path).to_pylist()
        rows[0]["end_event"] = 0
        pq.write_table(pa.Table.from_pylist(rows), fact_path)
        with self.assertRaisesRegex(ValueError, "boundary"):
            prepare_snapshot(str(self.source), self.root / "cache", "target")

    def test_overlapping_game_clock_blocks_replay(self):
        fact_path = self.source / "fact_possession" / "part.parquet"
        rows = pq.read_table(fact_path).to_pylist()
        rows[1]["start_seconds_remaining"] = 709
        pq.write_table(pa.Table.from_pylist(rows), fact_path)
        with self.assertRaisesRegex(ValueError, "overlap"):
            prepare_snapshot(str(self.source), self.root / "cache", "target")


if __name__ == "__main__":
    unittest.main()
