"""Choose features by paired forward-season comparisons, without opening the test fold."""
import argparse
from functools import lru_cache
from hashlib import sha256
import json
from pathlib import Path

import numpy as np
import pandas as pd

from scripts.simulation.context_knn import (BINS, DURATION_EDGES, ContextIndex,
                                            cell_key, outcome_codes)
from scripts.simulation.endgame_context import estimate_factors, is_close
from scripts.simulation.feature_history import (FAMILIES, SPEC, encode, fit_effects,
                                               label_turnovers, read_history)
from scripts.warehouse.verify_possession_features import read


def protocol_hash():
    return sha256(json.dumps(SPEC, sort_keys=True).encode()).hexdigest()


def mixture(index, rows, factors):
    """Mass by original outcome, and the part of that mass that will miss the buzzer."""
    @lru_cache(maxsize=None)
    def group(cell, clock, extra_ft):
        if extra_ft == 1:
            return index.histogram(cell, clock)
        ids = index.cells[cell]
        base = index.mass[ids]
        weights = base * np.where(index.tags["ft"][ids], extra_ft, 1.) / base.sum()
        over = index.duration[ids] > clock
        codes = index.codes[ids]
        return (np.bincount(codes, weights=weights, minlength=BINS),
                np.bincount(codes[over], weights=weights[over], minlength=BINS))

    @lru_cache(maxsize=None)
    def league(key, clock, extra_ft):
        full, lost = np.zeros(BINS), np.zeros(BINS)
        for cell, weight in index.nearest(key, SPEC["k"]):
            normal, censored = group(cell, clock, extra_ft)
            full += weight * normal
            lost += weight * censored
        return full, lost

    @lru_cache(maxsize=None)
    def matchup(team, opponent, venue):
        return index.ratios(SPEC["features"], team, opponent, venue)

    full, lost = np.empty((2, len(rows), BINS))
    for i, row in enumerate(rows.itertuples()):
        clock = row.start_seconds_remaining
        margin = row.start_margin_offense
        key = cell_key(row.period_no, clock, margin, row.start_type)
        factor = 1.
        if factors and is_close(row.period_no, clock, margin):
            factor = factors[int(np.sign(margin))]
        weights, censored = league(key, min(clock, index.max_duration), factor)
        ratios = matchup(row.offense_team_id, row.defense_team_id, row.is_home_offense)
        full[i] = ratios * weights
        lost[i] = ratios * censored
    return full, lost


def probabilities(full, lost, clock_bin, adjustment):
    """Apply extra factors to raw outcomes before the path simulator's clock cap."""
    scaled = (full - lost) * adjustment
    scaled[np.arange(len(full)), clock_bin] += (lost * adjustment).sum(axis=1)
    return scaled / scaled.sum(axis=1, keepdims=True)


def fold_frames(warehouse, features, season):
    prior = range(season - SPEC["train_seasons"], season)
    training = read_history(warehouse, features, list(prior), cutoff=f"{season - 20000}-10-01")
    validation = read_history(warehouse, features, [season])
    if (training.game_date.max() >= validation.game_date.min()
            or set(training.game_id).intersection(validation.game_id)):
        raise ValueError("Season overlap or temporal leakage")
    return training, validation


class FoldScores:
    """Cache base probabilities once so each candidate sees exactly the same starts."""
    def __init__(self, training, evaluation, forms):
        self.rows = evaluation.loc[evaluation.start_seconds_remaining.gt(0)].reset_index(drop=True)
        self.game_ids, self.games = pd.factorize(self.rows.game_id, sort=True)
        self.counts = np.bincount(self.game_ids)
        self.target = outcome_codes(self.rows.offense_points.to_numpy(), self.rows.duration_seconds.to_numpy())
        self.clock_bin = np.searchsorted(DURATION_EDGES, self.rows.start_seconds_remaining, side="right")
        plain = mixture(ContextIndex(training), self.rows, None)
        self.original = self.aggregate(probabilities(*plain, self.clock_bin, 1.))
        del plain

        labeled = label_turnovers(training)
        encoded, cuts = encode(labeled, forms)
        self.effects = fit_effects(labeled, encoded)
        self.bins, _ = encode(self.rows, forms, cuts)
        self.full, self.lost = mixture(ContextIndex(labeled), label_turnovers(self.rows),
                                       estimate_factors(training))
        self.running = np.ones_like(self.full)
        self.base = self.score()

    def adjustment(self, name):
        lookup = np.ones((6, BINS))  # Invalid / unknown observations use -1, the neutral row.
        for level, ratio in self.effects[name].items():
            lookup[level] = ratio
        return lookup[self.bins[name]]

    def score(self, candidate=None):
        weights = self.running if candidate is None else self.running * self.adjustment(candidate)
        weights = np.clip(weights, *SPEC["joint_bounds"])
        return self.aggregate(probabilities(self.full, self.lost, self.clock_bin, weights))

    def aggregate(self, probs):
        if not np.isfinite(probs).all() or (probs < -1e-12).any():
            raise ValueError("Invalid weighted distribution")
        scores = 1 + np.einsum("ij,ij->i", probs, probs) - 2 * probs[np.arange(len(probs)), self.target]
        return np.bincount(self.game_ids, weights=scores) / self.counts

    def add(self, name):
        self.running *= self.adjustment(name)


def paired(changes):
    rng = np.random.default_rng(SPEC["seed"])
    draws = rng.choice(changes, size=(SPEC["bootstrap_draws"], len(changes)))
    return np.quantile(draws.mean(axis=1), [.025, .975]).tolist()


def select(folds):
    def compare(name, before, after):
        deltas = [a - b for a, b in zip(after, before, strict=True)]
        changes = np.concatenate(deltas)
        low, high = paired(changes)
        per_season = {str(s): float(values.mean()) for s, values in zip(SPEC["validation"], deltas, strict=True)}
        return dict(feature=name, family=FAMILIES[name], brier=float(np.concatenate(after).mean()),
                    change=float(changes.mean()), low=low, high=high, **per_season)

    reference = [fold.base for fold in folds]
    single = [compare(name, reference, [fold.score(name) for fold in folds]) for name in FAMILIES]
    single.sort(key=lambda r: (r["brier"], r["feature"]))
    seen, chosen, forward = set(), [], []
    for candidate in single:
        if candidate["family"] in seen:
            continue
        seen.add(candidate["family"])
        name = candidate["feature"]
        after = [fold.score(name) for fold in folds]
        result = compare(name, reference, after)
        result["selected"] = result["high"] < 0 and all(result[str(s)] < 0 for s in SPEC["validation"])
        forward.append(result)
        if result["selected"]:
            chosen.append(name)
            for fold in folds:
                fold.add(name)
            reference = after
    return single, forward, chosen

def run_selection(warehouse, features, output):
    import pyarrow.dataset as ds
    if not (features / "readback.json").exists():
        raise ValueError("Verify the ETL readback before selection")
    output.mkdir(parents=True, exist_ok=False)
    forms = read(features / "team_form", ds.field("season_id") < SPEC["test"])
    folds, details = [], {}
    for season in SPEC["validation"]:
        training, evaluation = fold_frames(warehouse, features, season)
        fold = FoldScores(training, evaluation, forms)
        folds.append(fold)
        details[str(season)] = dict(train_games=int(training.game_id.nunique()),
                                    train_ends=str(training.game_date.max().date()),
                                    train_rows=len(training), score_starts=str(evaluation.game_date.min().date()),
                                    score_games=len(fold.games), score_rows=len(fold.rows),
                                    original_brier=fold.original.mean(), base_brier=fold.base.mean())
        print("Prepared", season, details[str(season)], flush=True)
        del training, evaluation
    single, forward, chosen = select(folds)
    for season, fold in zip(SPEC["validation"], folds, strict=True):
        details[str(season)]["selected_brier"] = fold.score().mean()
    pd.DataFrame(single).to_csv(output / "single.csv", index=False, float_format="%.10f")
    pd.DataFrame(forward).to_csv(output / "forward.csv", index=False, float_format="%.10f")
    receipt = json.loads((features / "receipt.json").read_text(encoding="utf-8"))
    lock = dict(version=SPEC["version"], protocol_sha256=protocol_hash(), etl_hashes=receipt["hashes"],
                selected=chosen, folds=details, candidates=len(single),
                selected_brier=np.concatenate([fold.score() for fold in folds]).mean(),
                base_brier=np.concatenate([fold.base for fold in folds]).mean(),
                original_brier=np.concatenate([fold.original for fold in folds]).mean())
    (output / "selection.json").write_text(json.dumps(lock, indent=2, allow_nan=False) + "\n",
                                           encoding="utf-8")
    print(pd.DataFrame(forward).to_string(index=False))
    print("Selected", chosen)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for field in ("warehouse", "features", "output"):
        parser.add_argument("--" + field, required=True, type=Path)
    run_selection(**vars(parser.parse_args()))


if __name__ == "__main__":
    main()
