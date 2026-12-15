"""Exploratory final-minute feature on validation games only. No holdout or UI use."""
import argparse
from bisect import bisect_right
import json
from pathlib import Path

import numpy as np
import pandas as pd

from scripts.simulation.context_artifact import LOCK
from scripts.simulation.context_data import read_split
from scripts.simulation.context_knn import BINS, DURATION_EDGES, ContextIndex, ContextModel, outcome_codes
from scripts.simulation.evaluate_context import validate_lock


def is_close(period, clock, margin):
    """The frozen model groups offense margins -2 through +2 together."""
    return (period >= 4) & (clock > 0) & (clock <= 60) & (abs(margin) <= 2)


def close_starts(rows):
    return rows.loc[is_close(rows.period_no, rows.start_seconds_remaining, rows.start_margin_offense)]


def estimate_factors(training):
    """Estimate relative FT odds, shrinking each signed group toward the pooled rate."""
    late = close_starts(training)
    weights = late.mass.to_numpy()
    ft = late.offensive_ft_attempts.to_numpy() > 0
    if not len(late) or not ft.any() or ft.all():
        raise ValueError("Need training examples both with and without an offensive free throw")
    pooled = np.average(ft, weights=weights)
    result = {}
    for sign in (-1, 0, 1):
        mask = np.sign(late.start_margin_offense.to_numpy()) == sign
        p = (weights[mask & ft].sum() + 100 * pooled) / (weights[mask].sum() + 100)
        result[sign] = float((p / (1 - p)) / (pooled / (1 - pooled)))
    return result


class EndgameModel(ContextModel):
    """Research sampler for run_paths. Derive the signal from each simulated score."""
    def __init__(self, index, home, away, features, k, factors):
        super().__init__(index, home, away, features, k)
        self.factors = factors

    def candidates(self, team, period, clock, margin, start_type):
        key, pool = super().candidates(team, period, clock, margin, start_type)
        factor = self.factors[int(np.sign(margin))] if is_close(period, clock, margin) else 1.
        return (*key, factor), pool

    def draw(self, rng, key, pool, weights):
        *base, factor = key
        if factor != 1.:
            weights = {**weights, "ft": factor * weights.get("ft", 1.)}
        return super().draw(rng, tuple(base), pool, weights)

    def predict(self, key, pool, clock, *, adjusted):
        """Integrate the sampler's weighted rows, including period-end censoring."""
        settings = (("ft", key[-1]),) if adjusted else ()
        result = np.zeros(BINS)
        ft = 0.
        for cell, similarity in pool:
            ids, cdf, _ = self._weighted_cell(cell, key[1], settings)
            mass = similarity * np.diff(cdf, prepend=0.)
            in_time = self.index.duration[ids] <= clock
            ft += mass[in_time & self.index.tags["ft"][ids]].sum()
            codes = np.where(in_time, self.index.codes[ids], bisect_right(DURATION_EDGES, clock))
            result += np.bincount(codes, weights=mass, minlength=BINS)
        return result / result.sum(), ft / result.sum()


def score_validation(index, validation, spec, factors):
    records = []
    for game_id, rows in close_starts(validation).groupby("game_id"):
        model = EndgameModel(index, rows.home_team_id.iloc[0], rows.away_team_id.iloc[0],
                             spec["features"], spec["k"], factors)
        for row in rows.itertuples():
            clock, margin = row.start_seconds_remaining, row.start_margin_offense
            key, pool = model.candidates(row.offense_team_id, row.period_no, clock, margin, row.start_type)
            actual_ft = int(row.offensive_ft_attempts > 0)
            target = outcome_codes(row.offense_points, row.duration_seconds)
            record = dict(row_id=row.Index, game=game_id, sign=int(np.sign(margin)), ft=actual_ft)
            for name in ("frozen", "signed"):
                p, ft = model.predict(key, pool, clock, adjusted=name == "signed")
                if name == "frozen":
                    ref = index.probabilities(key[2], clock, model.k, model.ratios[row.offense_team_id])
                    np.testing.assert_allclose(p, ref, rtol=0, atol=1e-12)
                record[name + "_p_ft"] = ft
                record[name + "_ft_brier"] = (ft - actual_ft) ** 2
                record[name + "_joint_brier"] = 1 + p.dot(p) - 2 * p[target]
            records.append(record)
    result = pd.DataFrame(records).set_index("row_id")
    if not result.index.is_unique:
        raise ValueError("Final-minute validation starts need unique row IDs")
    return result


def report(scores, factors):
    groups = []
    for sign, rows in scores.groupby("sign"):
        groups.append(dict(margin_sign=int(sign), odds_multiplier=factors[sign], starts=len(rows),
                           games=rows.game.nunique(), observed_ft_starts=int(rows.ft.sum()),
                           observed=rows.ft.mean(), frozen=rows.frozen_p_ft.mean(),
                           signed=rows.signed_p_ft.mean()))
    games = scores.groupby("game").mean()
    ids = np.random.default_rng(42).integers(len(games), size=(5000, len(games)))
    metrics = {}
    for metric in ("ft_brier", "joint_brier"):
        old, new = games["frozen_" + metric], games["signed_" + metric]
        diff = (new - old).to_numpy()
        interval = np.quantile(diff[ids].mean(axis=1), [.025, .975])
        metrics[metric] = dict(frozen=old.mean(), signed=new.mean(), change=diff.mean(),
                               descriptive_95pct=interval.tolist())
    return dict(split="validation", games=len(games), starts=len(scores),
                by_offense_margin=groups, equal_game_metrics=metrics)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--warehouse", required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    lock = json.loads(LOCK.read_text(encoding="utf-8"))
    training, _ = read_split(args.warehouse, "train")
    validate_lock(lock, training)
    validation, _ = read_split(args.warehouse, "validation")
    if sorted(validation.game_id.unique()) != lock["validation_game_ids"]:
        raise ValueError("Validation membership changed")
    factors = estimate_factors(training)
    scores = score_validation(ContextIndex(training), validation, lock["selected"], factors)
    results = report(scores, factors)
    results.update(training_starts=len(close_starts(training)), training_sha256=lock["training_sha256"])
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with args.output.open("x", encoding="utf-8") as output:
        json.dump(results, output, indent=2, allow_nan=False)
        output.write("\n")
    print(json.dumps(results, indent=2, allow_nan=False))


if __name__ == "__main__":
    main()
