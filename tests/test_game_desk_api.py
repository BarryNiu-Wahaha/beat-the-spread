"""Offline checks for the React Trader Console's local Python boundary."""

import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from scripts.game_monitor.web_api import GameDeskAPI, validated_scenario


class GameDeskAPITests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        cache = Path(self.temp.name)
        game = dict(game_id="demo", game_date="2023-04-09", home_team_id=1,
                    away_team_id=2, home_name="Home", away_name="Away")
        replay = [dict(period_no=4, start_event=1, offense_team_id=1,
                       start_seconds_remaining=10, start_type="made_shot",
                       end_type="made_shot", offense_points=2, duration_seconds=10)]
        manifest = dict(mode="emr_replay_only", game_id="demo", audit_status="accepted",
                        replay_possessions=1)
        for name, value in (("game", game), ("replay", replay), ("manifest", manifest)):
            (cache / f"{name}.json").write_text(json.dumps(value), encoding="utf-8")
        self.cache, self.game = cache, game

    def tearDown(self):
        self.temp.cleanup()

    def test_snapshot_exposes_only_accepted_replay_and_confirmed_states(self):
        api = GameDeskAPI(self.cache, "s3://bucket/bridge")
        snapshot = api.snapshot()
        self.assertEqual(snapshot["game"]["game_id"], "demo")
        self.assertEqual(len(snapshot["states"]), 2)
        self.assertEqual(snapshot["states"][0]["home_score"], 0)
        self.assertEqual(snapshot["states"][1]["home_score"], 2)
        self.assertNotIn("base_mass", snapshot)

    def test_forecast_rejects_invalid_scenario_and_stale_reply(self):
        sent = []

        def send(_bridge, _token, payload):
            sent.append(payload)
            return dict(request_id=payload["request_id"], revision=payload["request_id"])

        def receive(_bridge, _token):
            return dict(status="ready", request_id="someone-else", state_index=0,
                        game_id="demo", model_version="emr_conditional_v1")

        api = GameDeskAPI(self.cache, "s3://bucket/bridge", send=send, receive=receive)
        with self.assertRaisesRegex(ValueError, "Affected offense"):
            api.submit_forecast(dict(state_index=0, scenario=dict(
                team=3, horizon="Rest of game", spread=-6.5, weights={})))
        scenario = dict(team=1, horizon="Rest of game", spread=-6.5,
                        weights={"3pt": 1.25, "pace": 1})
        submitted = api.submit_forecast(dict(state_index=0, scenario=scenario))
        self.assertEqual(sent[0]["state"]["home_score"], 0)
        self.assertEqual(sent[0]["weights"]["3pt"], 1.25)
        self.assertEqual(api.forecast(submitted["request_id"])["status"], "pending")
        api.receive = lambda *_: dict(status="ready", request_id=submitted["request_id"],
                                      state_index=0, game_id="demo",
                                      model_version="emr_conditional_v1",
                                      result={"baseline": {"runs": 500}})
        self.assertEqual(api.forecast(submitted["request_id"])["result"]["baseline"]["runs"], 500)

    def test_research_search_does_not_generate_an_answer(self):
        row = dict(id="one", doc_id="doc", revision="v1", title="An injury report",
                   text="Home player listed", source="Official", url="https://example.test",
                   published_at_utc="2023-04-01", document_type="injury_report")
        api = GameDeskAPI(self.cache, "")
        with patch("scripts.game_monitor.web_api.research_rows", return_value=[row]), \
             patch("scripts.RAG.research_dashboard.answer_question") as answer:
            result = api.search_research(dict(question="Home player", method="keyword",
                                              kind="All sources", player=""))
        self.assertEqual(result["hits"][0]["id"], "one")
        answer.assert_not_called()


if __name__ == "__main__":
    unittest.main()
