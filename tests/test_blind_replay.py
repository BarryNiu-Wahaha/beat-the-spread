"""Blind replay tests use fictional prompts, no private NBA files or cloud services."""
import json
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import numpy as np
import pandas as pd

from scripts.game_monitor.blind_decisions import CONTROL_KEYS, DecisionBook, check_choice, fingerprint
from scripts.game_monitor.blind_replay import practice_cards
from scripts.simulation.blind_cases import baseline_view, evaluate, frozen_profiles, prefix_view
from scripts.warehouse.prepare_calibration import PLAN, digest


def synthetic_cards():
    deck = dict(practice_cards(), cohort="pilot")
    for number, card in enumerate(deck["cards"], 1):
        card["case"] = f"P{number:02d}"
    return deck


def submit_data(ticket, action="pass"):
    return dict(ticket=ticket, action=action, reason="" if action == "pass" else "Second unit slowed down",
                team=None if action == "pass" else "away",
                weights={} if action == "pass" else {k: (.8 if k == "pace" else 1.) for k in CONTROL_KEYS})


class TestBlindReplay(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.folder = self.root / "blind/pilot"
        self.folder.mkdir(parents=True)
        self.file = self.folder / "cards.json"
        self.file.write_text(json.dumps(synthetic_cards()), encoding="utf-8")
        self.book = DecisionBook(self.folder)

    def test_current_prompt_only_and_order_survives_restart(self):
        first = self.book.snapshot()
        self.assertEqual(first["card"]["case"], "P01")
        for hidden in ("P02", "game_id", "actual", "final", "private", "seed"):
            self.assertNotIn(hidden, json.dumps(first))
        self.book.submit(submit_data(first["ticket"], "adjust"))
        reopened = DecisionBook(self.folder)
        self.assertEqual(reopened.snapshot()["card"]["case"], "P02")
        self.assertEqual(reopened.records()[0]["decision"]["weights"]["pace"], .8)
        with self.assertRaises(ValueError):
            reopened.submit(submit_data(first["ticket"]))
        self.assertEqual(len(reopened.records()), 1)

    def test_no_grading_or_label_query_until_complete(self):
        with patch("scripts.simulation.blind_cases.read") as read:
            for _ in range(3):
                with self.assertRaisesRegex(ValueError, "remains closed"):
                    evaluate(self.root, "pilot", self.root, self.root / "scores.json")
                self.book.submit(submit_data(self.book.snapshot()["ticket"]))
            read.assert_not_called()
        self.assertEqual(len(self.book.records(require_closed=True)), 3)
        self.assertNotIn("card", self.book.snapshot())
        with self.assertRaises(ValueError):
            self.book.submit(submit_data("old"))

    def test_invalid_choices_do_not_advance(self):
        change = submit_data(self.book.snapshot()["ticket"], "adjust")
        for invalid in (dict(action="unknown"), dict(reason=" "), dict(team="other"),
                        dict(weights={}), dict(weights={k: 1 for k in CONTROL_KEYS}),
                        dict(weights=dict(change["weights"], pace=True)),
                        dict(weights=dict(change["weights"], ft=2)), dict(reason="x"*301)):
            with self.assertRaises(ValueError):
                self.book.submit(dict(change, **invalid))
        with self.assertRaises(ValueError):
            check_choice(dict(change, action="pass"))
        self.assertEqual(self.book.snapshot()["done"], 0)

    def test_deck_changes_and_changed_log_are_detected(self):
        self.book.submit(submit_data(self.book.snapshot()["ticket"]))
        deck = synthetic_cards()
        deck["cards"][0]["home_score"] += 1
        self.file.write_text(json.dumps(deck), encoding="utf-8")
        with self.assertRaises(ValueError):
            DecisionBook(self.folder).snapshot()
        db = sqlite3.connect(self.book.database)
        try:
            db.execute("UPDATE decisions SET digest='changed'")
            db.commit()
        finally:
            db.close()
        with self.assertRaises(ValueError):
            self.book.records()

    def test_no_second_half_or_reserved_teams_enter_features(self):
        with self.assertRaises(ValueError):
            prefix_view(pd.DataFrame(dict(period_no=[1, 3])))
        with self.assertRaises(ValueError):
            frozen_profiles(None, pd.DataFrame(dict(game_date=pd.to_datetime(["2006-04-01"]))))
        home = prefix_view(pd.DataFrame(dict(
            period_no=[1]*25 + [2]*25,
            duration_seconds=[13]*30 + [16]*10 + [11]*10,
            offense_points=[0, 2, 0, 2, 1]*10, fg3_attempts=[1, 0, 1, 0, 0]*10,
            fg2_attempts=[0, 1, 0, 1, 0]*10, offensive_ft_attempts=[0, 0, 0, 0, 2]*10,
            turnovers=[0, 0, 1, 0, 0]*10)))
        self.assertEqual(home["previous"]["pace"], 16.)
        self.assertEqual(home["recent"]["pace"], 11.)
        self.assertEqual(home["recent"]["three"], 4)

    def test_nested_leak_is_rejected(self):
        deck = synthetic_cards()
        deck["cards"][0]["home"]["recent"]["actual"] = 113
        self.file.write_text(json.dumps(deck), encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "Invalid deck"):
            DecisionBook(self.folder)

    def test_sealed_synthetic_trial_scores_every_choice(self):
        draws = np.tile(np.array([[6, 204], [-4, 200]]), (PLAN["paths"] // 2, 1))
        changed = draws + [2, 0]
        lock = {"mapping": {"q3_open": {"total": PLAN["edges"]}}}
        deck = dict(synthetic_cards(), lock=fingerprint(lock))
        keys = []
        for i, card in enumerate(deck["cards"]):
            card["forecast"] = baseline_view(draws)
            state = dict(period=3, clock=720, start_type="period_start", home_team_id=1,
                         away_team_id=2, offense_team_id=1 if card["offense"] == "home" else 2,
                         home_score=card["home_score"], away_score=card["away_score"])
            keys.append(dict(game_id=str(i), state=state, seq=100, factors={}))
        self.file.write_text(json.dumps(deck), encoding="utf-8")
        book = DecisionBook(self.folder)
        for action in ("adjust", "pass", "pass"):
            book.submit(submit_data(book.snapshot()["ticket"], action))
        np.savez(self.folder / "paths.npz", paths=[draws]*3)
        manifest = dict(deck=book.root, cases=keys, paths=digest(self.folder / "paths.npz"))
        (self.folder / "private.json").write_text(json.dumps(manifest), encoding="utf-8")
        fixtures = pd.DataFrame(dict(game_id=["0","1","2"], home_final=[105,109,95], away_final=[100,91,101]))
        output = self.root / "result.json"
        namespace = "scripts.simulation.blind_cases."
        with patch(namespace + "locked_map", return_value=lock), patch(namespace + "history"), \
             patch(namespace + "fit", return_value=(None, {})), patch(namespace + "read", return_value=fixtures) as read, \
             patch(namespace + "simulate", side_effect=[changed, draws, draws, draws, changed]) as run:
            with self.assertRaisesRegex(ValueError, "Baseline paths differ"):
                evaluate(self.root, "pilot", self.root, output)
            read.assert_not_called()
            evaluate(self.root, "pilot", self.root, output)
            self.assertEqual(run.call_args.args[-2:], (2, {"pace": .8}))
            read.assert_called_once()
        result = json.loads(output.read_text(encoding="utf-8"))
        self.assertEqual((result["games"], result["adjusted"], result["passes"]), (3, 1, 2))
        self.assertEqual(result["source"], "recorded_decisions")
        self.assertEqual(result["chain"], fingerprint(book.records()[-1]))
        self.assertEqual(result["means"]["A"], result["means"]["B"])
        self.assertAlmostEqual(result["differences"]["D_minus_B"]["joint_crps"][0],
                               (result["adjusted_only"]["D"]["joint_crps"]
                                - result["adjusted_only"]["B"]["joint_crps"]) / 3)

    def test_public_forecast_uses_only_simulated_scores(self):
        result = baseline_view(np.array([[4, 190], [-2, 198], [1, 201]]))
        self.assertAlmostEqual(result["home_win"], .6667)
        self.assertEqual(result["margin"]["mean"], 1.)
        self.assertEqual(result["total"]["low"], 190)


if __name__ == "__main__":
    unittest.main()
