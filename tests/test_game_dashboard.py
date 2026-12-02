"""End-user navigation check for the single-game Streamlit dashboard."""

import json
import os
from pathlib import Path
import tempfile
import unittest

import pyarrow as pa
import pyarrow.parquet as pq
from streamlit.testing.v1 import AppTest

from scripts.warehouse.game_dashboard import set_playback, tick_playback


class DashboardTests(unittest.TestCase):
    def test_auto_play_follows_simpy_game_clock_not_one_possession_per_second(self):
        timeline = [dict(feed_elapsed=0), dict(feed_elapsed=18),
                    dict(feed_elapsed=25)]
        state = {"playing": True, "replay_index": 0,
                 "playback_elapsed": 0, "playback_anchor_wall": 100,
                 "playback_anchor_elapsed": 0}
        self.assertTrue(tick_playback(state, 101, timeline))
        self.assertEqual(state["replay_index"], 0)
        self.assertEqual(state["playback_elapsed"], 1)
        self.assertFalse(tick_playback(state, 101.2, timeline))
        self.assertTrue(tick_playback(state, 118, timeline))
        self.assertEqual(state["replay_index"], 1)
        self.assertTrue(tick_playback(state, 125, timeline))
        self.assertEqual(state["replay_index"], 2)
        self.assertFalse(state["playing"])

    def test_auto_play_pause_resume_and_late_poll(self):
        timeline = [dict(feed_elapsed=0), dict(feed_elapsed=18),
                    dict(feed_elapsed=25)]
        state = {"playing": True, "replay_index": 0,
                 "playback_elapsed": 0, "playback_anchor_wall": 100,
                 "playback_anchor_elapsed": 0}
        tick_playback(state, 105, timeline)
        set_playback(state, False, 107, timeline)
        self.assertEqual(state["playback_elapsed"], 7)
        self.assertFalse(tick_playback(state, 200, timeline))
        set_playback(state, True, 200, timeline)
        tick_playback(state, 211, timeline)
        self.assertEqual(state["replay_index"], 1)
        self.assertEqual(state["playback_elapsed"], 18)

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.cache = Path(self.temp.name)
        self.previous = os.environ.get("GAME_MONITOR_CACHE")
        os.environ["GAME_MONITOR_CACHE"] = str(self.cache)
        game = dict(game_id="demo", game_date="2023-04-09", home_team_id=1,
                    away_team_id=2, home_name="Home", away_name="Away",
                    home_final=2, away_final=3)
        rows = [dict(game_id="demo", period_no=4, start_event=1, end_event=2,
                     offense_team_id=2, is_home_offense=False,
                     start_seconds_remaining=20, start_margin_offense=0,
                     start_type="made_shot", end_type="made_shot", offense_points=3,
                     duration_seconds=10, fg2_attempts=0, fg3_attempts=1,
                     offensive_ft_attempts=0, turnovers=0, rule_version="batch_v3"),
                dict(game_id="demo", period_no=4, start_event=2, end_event=3,
                     offense_team_id=1, is_home_offense=True,
                     start_seconds_remaining=10, start_margin_offense=-3,
                     start_type="made_shot", end_type="period_end", offense_points=2,
                     duration_seconds=10, fg2_attempts=1, fg3_attempts=0,
                     offensive_ft_attempts=0, turnovers=0, rule_version="batch_v3")]
        sample = {**rows[1], "game_id": "past", "duration_seconds": 13,
                  "start_seconds_remaining": 13, "end_type": "made_shot"}
        (self.cache / "game.json").write_text(json.dumps(game), encoding="utf-8")
        (self.cache / "replay.json").write_text(json.dumps(rows), encoding="utf-8")
        (self.cache / "manifest.json").write_text(json.dumps(dict(game_id="demo",
            audit_status="accepted", replay_possessions=2, retained_samples=1,
            baseline_runs=3, model_version="simpy_empirical_v2")), encoding="utf-8")
        (self.cache / "baselines.json").write_text(json.dumps([
            dict(state_index=0, win_prob_home=.4, margin_mean=-1, total_mean=5,
                 cover_prob_home=.2, runs=3, model_version="simpy_empirical_v2"),
            dict(state_index=1, win_prob_home=.3, margin_mean=-2, total_mean=6,
                 cover_prob_home=.1, runs=3, model_version="simpy_empirical_v2")]), encoding="utf-8")
        pq.write_table(pa.Table.from_pylist([sample]), self.cache / "samples.parquet")

    def tearDown(self):
        if self.previous is None:
            os.environ.pop("GAME_MONITOR_CACHE", None)
        else:
            os.environ["GAME_MONITOR_CACHE"] = self.previous
        self.temp.cleanup()

    def test_monitor_step_is_kept_when_opening_simulator(self):
        script = Path(__file__).resolve().parents[1] / "scripts/warehouse/game_dashboard.py"
        app = AppTest.from_file(str(script)).run(timeout=15)
        self.assertFalse(app.exception)
        self.assertIn("Game Monitoring", [x.value for x in app.title])
        app.button(key="next_possession").click().run(timeout=15)
        self.assertEqual(app.session_state["replay_index"], 1)
        app.button(key="open_simulator").click().run(timeout=15)
        self.assertEqual(app.session_state["page"], "What-if Simulator")
        self.assertEqual(app.session_state["replay_index"], 1)
        self.assertIn("What-if Simulator", [x.value for x in app.title])
        app.button(key="run_comparison").click().run(timeout=15)
        self.assertFalse(app.exception)
        self.assertEqual(app.session_state["comparison"]["state_index"], 1)
        self.assertEqual(app.session_state["comparison"]["baseline"]["runs"], 1000)
        self.assertIn("Final margin distribution", [x.value for x in app.subheader])
        self.assertIn("Final total distribution", [x.value for x in app.subheader])
        app.slider(key="weight_3pt").set_value(2.0).run(timeout=15)
        self.assertEqual(app.session_state["scenario"]["weights"]["3pt"], 2.0)
        self.assertEqual(app.session_state["comparison"]["weights"]["3pt"], 1.0)
        self.assertNotIn("Baseline vs trader scenario", [x.value for x in app.subheader])

    def test_research_entry_is_marked_retrospective(self):
        script = Path(__file__).resolve().parents[1] / "scripts/warehouse/game_dashboard.py"
        app = AppTest.from_file(str(script)).run(timeout=15)
        app.sidebar.radio[0].set_value("Research & Review").run(timeout=15)
        self.assertFalse(app.exception)
        self.assertTrue(any("Retrospective research" in item.value for item in app.warning))

    def test_incomplete_baseline_cache_is_rejected(self):
        manifest_path = self.cache / "manifest.json"
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        del manifest["baseline_runs"]
        manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
        script = Path(__file__).resolve().parents[1] / "scripts/warehouse/game_dashboard.py"
        app = AppTest.from_file(str(script)).run(timeout=15)
        self.assertTrue(any("snapshot unavailable" in item.value for item in app.error))


if __name__ == "__main__":
    unittest.main()
