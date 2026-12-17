"""Development-only checks of whether team-specific observations add predictive value."""
import argparse
from collections import defaultdict
import json
from pathlib import Path

import numpy as np
import pandas as pd

from scripts.simulation.context_knn import BINS
from scripts.simulation.evaluate_roster import verify_lock
from scripts.simulation.roster_history import PLAN, eligible, game_histograms, smooth
from scripts.simulation.select_roster_features import Scores, interval


def controls(games, index, actual):
    """Match each team's exposure but replace its new outcomes with a league mix."""
    preseason = np.bincount(index.codes, weights=index.mass, minlength=BINS)
    preseason /= preseason.sum()
    observed = game_histograms(eligible(games))
    totals = np.zeros(BINS)
    current = defaultdict(lambda: np.zeros(BINS))
    result = {"shrink": {}, "pooled": {}}
    fixtures = games[["game_date", "game_id", "home_team_id", "away_team_id"]].drop_duplicates()

    for _, day in fixtures.groupby("game_date", sort=True):
        # All games that day see the same league. No same-day results enter it.
        pooled = totals / totals.sum() if totals.sum() else preseason
        pairs = []
        for game in day.itertuples(index=False):
            home, away = game.home_team_id, game.away_team_id
            pairs.extend([(game.game_id, home, away), (game.game_id, away, home)])
        for gid, offense, defense in pairs:
            ratios = {name: np.ones(BINS) for name in ("shrink", "pooled", "update")}
            for key in (("offense", offense), ("defense", defense)):
                prior = index.profiles.get(key, np.ones(BINS))
                n = current[key].sum()
                for name, counts in (("shrink", n * preseason), ("pooled", n * pooled),
                                     ("update", current[key])):
                    ratios[name] *= smooth(counts, preseason, prior) / prior
            np.testing.assert_allclose(ratios["update"], actual[gid, offense], rtol=0, atol=1e-12)
            for name in result:
                result[name][gid, offense] = ratios[name]
        for gid, offense, defense in pairs:
            count = observed[gid, offense]
            current["offense", offense] += count
            current["defense", defense] += count
            totals += count
    return result


def summarize(scores):
    result = {"games": len(scores), "brier": scores.mean().to_dict(), "differences": {}}
    for name, base in [("shrink", "frozen"), ("pooled", "shrink"), ("update", "pooled"),
                       ("update", "shrink"), ("update", "frozen")]:
        delta = (scores[name] - scores[base]).to_numpy()
        result["differences"][name + "_minus_" + base] = [float(delta.mean()), *interval(delta)]
    return result


def development(inputs, warehouse):
    lock = verify_lock(inputs)
    runs, report = [], {}
    for season in PLAN["selection_seasons"]:
        fold = Scores(inputs, warehouse, season, ["update"], [])
        fold.teams.update(controls(fold.games, fold.index, fold.teams["update"]))
        scores = pd.DataFrame({name: fold.score(name, []) for name in ("frozen", "shrink", "pooled", "update")},
                              index=fold.keys)
        report[str(season)] = summarize(scores)
        runs.append(scores)
        del fold
    combined = pd.concat(runs, verify_integrity=True)
    np.testing.assert_allclose(combined.frozen.mean(), lock["base_brier"], rtol=0, atol=1e-12)
    report["combined"] = summarize(combined)
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("inputs", "warehouse", "output"):
        parser.add_argument("--" + name, type=Path, required=True)
    args = parser.parse_args()
    report = development(args.inputs, args.warehouse)
    with args.output.open("x", encoding="utf-8") as file:
        json.dump(report, file, indent=2, allow_nan=False)
        file.write("\n")
    print(report["combined"])
