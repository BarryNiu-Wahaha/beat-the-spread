"""Reuse integrity and fixed-budget stronger-weight experiment checks."""

from copy import deepcopy
import json
from pathlib import Path
import unittest

from scripts.simulation import trader_value as value
from scripts.simulation import trader_strength as strength
from scripts.simulation import run_trader_validation as launch
from scripts.simulation.emr_trader_strength import distributed_variants
from scripts.simulation.emr_simulation_engine import CompactModel, run_paths, summarize
from test_emr_simulation_engine import pool_row, STATE


def source_fixture():
    config = value.default_config()
    config.update(games=[dict(game_id="fixture", date="2023-01-12")],
                  mask_repeats=2, handles_per_game=[100000], home_stake_fractions=[.5],
                  scenario_volume_retention=[1], batch_costs=[250])
    root = "s3://draftkings-datalake/nba-sim/simulation/validation/trader70/source-fixture"
    config.update(reuse_run=root, strength_multipliers=[1.5, 1.8, 2.0], skill_counts=[7, 8],
                  reuse_config_uri=root + "/sources/config.json")
    game = dict(game_id="fixture", game_date="2023-01-12", home_team_id=1,
                away_team_id=2, home_final=100, away_final=90)
    prediction = dict(runs=1000, win_prob_home=.6, margin_mean=9, total_mean=195)
    rows = [dict(game=game, decision=i, feature="3pt", direction=1,
                 seed=f"{config['seed']}:fixture:{i}", state=dict(index=i),
                 baseline=dict(prediction), up=dict(prediction), down=dict(prediction))
            for i in range(10)]
    summary = dict(model_manifests=[dict(game_id="fixture", target_date="2023-01-12",
                                       latest_training_date="2023-01-11", pool_rows=1,
                                       model_path=root + "/models/fixture/outcome_pool")])
    success = dict(games=1, decisions=10)
    return config, rows, summary, success


class StrengthTests(unittest.TestCase):
    def test_eight_call_masks_upgrade_exactly_one_old_error(self):
        old = value.correctness_masks(42, 20)
        new = value.correctness_masks(42, 20, correct=8)
        for seven, eight in zip(old, new):
            self.assertEqual(len(eight), 8)
            self.assertTrue(set(seven) < set(eight))
        self.assertEqual(old, value.correctness_masks(42, 20, correct=7))

    def test_eighty_percent_is_reported_truthfully(self):
        config, rows, _, _ = source_fixture()
        config['correct_decisions_per_game'] = 8
        report = value.build_report(config, rows)
        self.assertEqual(report['assumed_judgment_accuracy'], .8)
        self.assertTrue(all(len(mask) == 8 for mask in report['correctness_masks']['fixture']))
        self.assertIn('80%', value.presentation_text(config, report))

    def test_source_reuse_rejects_missing_duplicate_or_changed_inputs(self):
        config, rows, summary, success = source_fixture()
        strength.validate_source(config, config, rows, summary, success)
        for bad_rows in (rows[:-1], rows[:-1] + [rows[0]]):
            with self.assertRaises(ValueError):
                strength.validate_source(config, config, bad_rows, summary, success)
        for key, changed in [('seed', 1), ('paths_per_forecast', 2000), ('active_home_possessions', 5)]:
            altered = {**config, key: changed}
            with self.assertRaises(ValueError):
                strength.validate_source(altered, config, rows, summary, success)

    def test_reuses_baseline_and_seed_and_only_requests_six_new_variants(self):
        config, rows, _, _ = source_fixture()
        calls = []

        def forecast(state, variants, seed):
            calls.append((state, variants, seed))
            return {key: {**rows[0]['baseline'], 'margin_mean': 11} for key in variants}

        output = strength.reforecast(rows, config, forecast)
        self.assertEqual(len(calls), 10)
        for row, call in zip(rows, calls):
            self.assertEqual(len(call[1]), 6)
            self.assertTrue(all(weights for weights in call[1].values()))
            self.assertEqual(call[2], row['seed'])
            self.assertEqual(sorted(round(next(iter(w.values())), 8) for w in call[1].values()),
                             sorted([1.5, 1.8, 2.0, round(1/1.5,8), round(1/1.8,8), .5]))
        for multiplier in config['strength_multipliers']:
            self.assertEqual(output[multiplier][0]['baseline'], rows[0]['baseline'])

    def test_sweep_packaging_counts_only_new_forecasts(self):
        config, _, _, _ = source_fixture()
        config['reuse_engine_sha256'] = launch.file_hash('emr_simulation_engine.py')
        plan = launch.submission_plan(config, 'strength-fixture')
        self.assertEqual(plan['forecasts'], 60)
        self.assertEqual(plan['full_paths'], 60000)
        args = plan['step']['HadoopJarStep']['Args']
        self.assertIn(plan['jobs'] + '/emr_trader_strength.py', args)
        self.assertFalse(any('build_emr_simulation_model.py' in item for item in args))

    def test_source_reuse_rejects_future_model_and_foreign_model_path(self):
        config, rows, summary, success = source_fixture()
        for field, changed in [('latest_training_date', '2023-01-12'),
                               ('model_path', 's3://other/model')]:
            altered = deepcopy(summary)
            altered['model_manifests'][0][field] = changed
            with self.assertRaises(ValueError):
                strength.validate_source(config, config, rows, altered, success)

    def test_batched_sampler_matches_independent_seeded_paths(self):
        class Rdd:
            def __init__(self, rows):
                self.rows = list(rows)
            def mapPartitions(self, operation):
                cut = len(self.rows) // 2 + 1
                return Rdd(list(operation(iter(self.rows[:cut]))) + list(operation(iter(self.rows[cut:]))))
            def collect(self):
                return self.rows
        class Context:
            def parallelize(self, rows, partitions):
                return Rdd(rows)
        class Spark:
            sparkContext = Context()
        class Payload:
            value = [pool_row('all', count=100)]
        config = {**value.default_config(), 'paths_per_forecast': 5}
        variants = {'a:up': {'3pt': 1.5}, 'a:down': {'3pt': 1/1.5},
                    'b:up': {'3pt': 1.8}, 'b:down': {'3pt': 1/1.8},
                    'c:up': {'3pt': 2}, 'c:down': {'3pt': .5}}
        state = {**STATE, 'clock': 60}
        actual = distributed_variants(Spark(), Payload(), state, variants, 42, config)
        for name, weights in variants.items():
            expected = summarize(run_paths(CompactModel(Payload.value), state, weights, 1, 42,
                                           range(5), 10, diagnostic_possessions=10), 0)
            self.assertEqual(actual[name], expected)


if __name__ == '__main__':
    unittest.main()
