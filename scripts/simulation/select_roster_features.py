"""Select v4 features by whole games in two development seasons, without loading test outcomes."""
import argparse
from hashlib import sha256
import json
from pathlib import Path

import numpy as np
import pandas as pd

from scripts.simulation.context_knn import BINS, DURATION_EDGES, outcome_codes
from scripts.simulation.feature_history import fit_effects, label_turnovers
from scripts.simulation.feature_model import fit
from scripts.simulation.roster_history import (PLAN, encode, evaluation_rows, fingerprint,
                                                team_adjustments, training_rows)
from scripts.simulation.select_features import mixture, probabilities


def interval(values):
    rng = np.random.default_rng(PLAN["seed"])
    boot = rng.choice(values, (PLAN["bootstrap_draws"], len(values)))
    return np.quantile(boot.mean(axis=1), [.025, .975]).tolist()


def panel_digest(inputs, seasons):
    return {str(s): sha256((inputs / f"{s}.parquet").read_bytes()).hexdigest() for s in seasons}


def factors_by_level(effects, labels):
    lookup = np.ones((max(max(effects, default=-1), int(labels.max())) + 2, BINS))
    for level, weights in effects.items():
        lookup[level] = weights
    # Missing values use the neutral last row.
    return lookup[labels]


class Scores:
    """Use the simulator's exact one-step probabilities, including the period-end cap."""
    def __init__(self, inputs, warehouse, season, variants, features):
        training = training_rows(inputs, season)
        games, self.technical = evaluation_rows(inputs, warehouse, season, training)
        self.season = season
        self.info = dict(train_games=training.game_id.nunique(), train_rows=len(training),
                         train_last=str(training.game_date.max().date()),
                         first=str(games.game_date.min().date()), last=str(games.game_date.max().date()))
        self.index, self.rules = fit(training)
        pre = pd.read_parquet(inputs / "pregame.parquet", filters=[("game_id", "in", games.game_id.unique().tolist())])
        self.teams = team_adjustments(training, games, self.index,
                                      pre.set_index(["game_id", "team_id"]).to_dict("index"), variants)
        labels, cuts = encode(training)
        self.effects = fit_effects(label_turnovers(training), {name: labels[name] for name in features})
        self.games = games
        self.rows = games.loc[games.start_seconds_remaining.gt(0)].reset_index(drop=True)
        self.labels, _ = encode(self.rows, cuts)
        self.positions, self.keys = pd.factorize(self.rows.game_id, sort=True)
        self.counts = np.bincount(self.positions)
        self.info.update(games=len(self.keys), starts=len(self.rows))
        self.matchups, self.pairs = pd.factorize(
            pd.MultiIndex.from_frame(self.rows[["game_id", "offense_team_id"]]))
        self.full, self.lost = mixture(self.index, label_turnovers(self.rows), self.rules["ft"])
        self.timeout = factors_by_level({int(k): v for k, v in self.rules["timeout"].items()},
                                        self.rows.after_timeout.to_numpy())
        self.clock = np.searchsorted(DURATION_EDGES, self.rows.start_seconds_remaining, side="right")
        self.target = outcome_codes(self.rows.offense_points.to_numpy(), self.rows.duration_seconds.to_numpy())

    def distribution(self, variant, names):
        adjust = self.timeout.copy()
        for name in names:
            adjust *= factors_by_level(self.effects[name], self.labels[name])
        adjust = np.clip(adjust, .5, 2.)
        if variant != "frozen":
            values = np.array([self.teams[variant][key] for key in self.pairs])
            adjust *= values[self.matchups]
        p = probabilities(self.full, self.lost, self.clock, adjust)
        if (not np.isfinite(p).all() or (p < -1e-12).any() or not np.allclose(p.sum(axis=1), 1)):
            raise ValueError("Invalid probabilities")
        return p

    def one_step(self, variant, names):
        p = self.distribution(variant, names)
        return 1 + np.einsum("ij,ij->i", p, p) - 2 * p[np.arange(len(p)), self.target]

    def score(self, variant, names):
        return np.bincount(self.positions, weights=self.one_step(variant, names)) / self.counts

    def release_history(self):
        # The validation sweep needs only cached arrays, never simulation paths.
        del self.index, self.technical, self.games, self.rows


def comparison(name, before, after):
    differences = [a - b for a, b in zip(after, before, strict=True)]
    delta = np.concatenate(differences)
    low, high = interval(delta)
    seasons = {str(s): float(d.mean()) for s, d in zip(PLAN["selection_seasons"], differences, strict=True)}
    return dict(feature=name, brier=float(np.concatenate(after).mean()), change=float(delta.mean()),
                low=low, high=high, **seasons, passed=high < 0 and max(seasons.values()) < 0)


def select(inputs, warehouse, output):
    output.mkdir(parents=True, exist_ok=False)
    folds = []
    for season in PLAN["selection_seasons"]:
        fold = Scores(inputs, warehouse, season, PLAN["team_variants"], PLAN["effects"])
        fold.release_history()
        folds.append(fold)
        print("Validation", season, fold.info, flush=True)

    def scores(team, names=()):
        return [fold.score(team, names) for fold in folds]

    base = scores("frozen")
    teams = [comparison(name, base, scores(name)) for name in PLAN["team_variants"]]
    order = lambda r: (r["brier"], r["feature"])
    teams.sort(key=order)
    best = next((r["feature"] for r in teams if r["passed"]), "frozen")
    for row in teams:
        row["selected"] = row["feature"] == best
    reference = scores(best)
    singles = [comparison(name, reference, scores(best, [name])) for name in PLAN["effects"]]
    singles.sort(key=order)
    forward, chosen = [], []
    for row in singles:
        name = row["feature"]
        after = scores(best, chosen + [name])
        change = comparison(name, reference, after)
        forward.append(change)
        if change["passed"]:
            chosen.append(name)
            reference = after
    for filename, table in (("teams", teams), ("single", singles), ("forward", forward)):
        pd.DataFrame(table).to_csv(output / f"{filename}.csv", index=False, float_format="%.10f")
    seasons = PLAN["selection_seasons"]
    lock = dict(version=PLAN["version"], protocol_sha256=fingerprint(PLAN),
                validation_inputs=panel_digest(inputs, range(min(seasons) - PLAN["train_seasons"], max(seasons)+1)),
                base_brier=float(np.concatenate(base).mean()), selected_brier=float(np.concatenate(reference).mean()),
                team=best, features=chosen, folds={str(f.season): f.info for f in folds})
    (output / "selection.json").write_text(json.dumps(lock, indent=2, allow_nan=False) + "\n", encoding="utf-8")
    print(pd.DataFrame(teams).to_string(index=False))
    print(pd.DataFrame(forward).to_string(index=False))
    print("Locked", best, chosen, lock["base_brier"], lock["selected_brier"])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("inputs", "warehouse", "output"):
        parser.add_argument("--" + name, type=Path, required=True)
    select(**vars(parser.parse_args()))
