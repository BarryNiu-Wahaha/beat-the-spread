"""Cross-check the v5 test against the warehouse and export paired checkpoint intervals."""
import argparse
import json
from pathlib import Path

import numpy as np
import pandas as pd

from scripts.simulation.calibrate_forecasts import read_cases
from scripts.simulation.calibration_replay import locked_map, tasks_for_season
from scripts.simulation.calibration_scores import averages, contrast, score
from scripts.simulation.path_calibration import path_weights
from scripts.simulation.roster_history import fingerprint
from scripts.warehouse.prepare_calibration import PLAN, digest


def independent_scores(case, weights):
    """Compute CRPS using the integral of the squared CDF error on integer score bins."""
    paths, actual = case["paths"], case["actual"]
    values = {}
    for i, name in enumerate(("margin", "total")):
        low = int(min(paths[:, i].min(), actual[i]))
        high = int(max(paths[:, i].max(), actual[i]))
        pdf = np.bincount(paths[:, i] - low, weights=weights, minlength=high - low + 1)
        difference = pdf.cumsum()[:-1] - (np.arange(low, high) >= actual[i])
        values[name + "_crps"] = difference.dot(difference)
        values[name + "_mae"] = abs(pdf.dot(np.arange(low, high + 1)) - actual[i])
    return values


def check_records(root, warehouse, events, cases):
    season = PLAN["test"]
    tasks, truth = tasks_for_season(root / "dev", root / "test", season, warehouse, events)
    starts = {(g, name): (seq, state) for g, _, queries, _ in tasks for name, seq, state in queries}
    season_rows = pd.read_parquet(root / "test" / f"{season}.parquet")
    if not season_rows.game_date.lt(PLAN["blind_from"]).all():
        raise ValueError("Reserved games reached the test")
    # Reconstruct the mechanical rule using elapsed time sums to check the threshold exactly.
    home = season_rows.loc[season_rows.period_no.le(2) & season_rows.is_home_offense]
    change = home.groupby("game_id").duration_seconds.apply(
        lambda seconds: seconds.iloc[-10:].sum() - seconds.iloc[-20:-10].sum())
    actual_plays = {}
    for case in cases:
        gid, label = case["game_id"], case["checkpoint"]
        seq, state = starts[gid, label]
        margin, total = case["paths"].T
        if seq != case["seq"] or (margin == 0).any() or ((total - margin) % 2).any():
            raise ValueError("Start mismatch or illegal terminal score")
        if ((total + margin) / 2 < state["home_score"]).any() or ((total - margin) / 2 < state["away_score"]).any():
            raise ValueError("A path erased points already scored")
        np.testing.assert_array_equal(truth[gid], case["actual"])
        if case["arm"] == "C":
            shift = change[gid]
            factor = 1.2 if shift <= -20 else 1 / 1.2 if shift >= 20 else 1.
            if case["pace"] != factor:
                raise ValueError("Pace rule does not use the expected first-half shift")
            if factor == 1.:
                np.testing.assert_array_equal(case["paths"], actual_plays[gid])
        elif label == "q3_open":
            actual_plays[gid] = case["paths"]


def verify(root, warehouse, events, output):
    lock = locked_map(root / "dev")
    published = json.loads((root / "evaluate/test.json").read_text(encoding="utf-8"))
    if (published["lock"] != fingerprint(lock)
            or published["test_forecasts_sha256"] != digest(root / "test.npz")):
        raise ValueError("Test source changed")
    cases = read_cases(root, "test")
    check_records(root, warehouse, events, cases)
    baseline = [r for r in cases if r["arm"] == "A"]
    proxy = [r for r in cases if r["arm"] == "C"]
    automated = json.loads((root / "evaluate/automated.json").read_text(encoding="utf-8"))
    scored, error = {}, 0.
    for name in "ABCD":
        data = baseline if name in "AB" else proxy
        mapping = lock["mapping"] if name in "BD" else None
        scored[name] = score(data, mapping)
        independent = pd.DataFrame([independent_scores(r, path_weights(r["paths"], r["checkpoint"], mapping))
                                    for r in data])
        error = max(error, (scored[name][independent.columns] - independent).abs().to_numpy().max())
        results = averages(scored[name])
        if name in "AB":
            for key, value in results.items():
                np.testing.assert_allclose(value, published["means"][name][key], atol=1e-12, rtol=0)
        halftime = scored[name].loc[scored[name].checkpoint.eq("q3_open")]
        for key, value in averages(halftime).items():
            np.testing.assert_allclose(value, automated["means"][name][key], atol=1e-12, rtol=0)
    if error > 1e-10:
        raise ValueError("Independent scores disagree")
    rows = []
    for checkpoint in PLAN["checkpoints"]:
        a, b = [scored[key].loc[scored[key].checkpoint.eq(checkpoint)] for key in "AB"]
        before, after = averages(a), averages(b)
        for metric, (delta, low, high) in contrast(b, a).items():
            rows.append(dict(checkpoint=checkpoint, games=len(a), metric=metric, A=before[metric],
                             B=after[metric], delta=delta, low=low, high=high))
    pd.DataFrame(rows).to_csv(output, index=False, mode="x", float_format="%.10f")
    print(len(baseline), "paired starts", len(proxy), "halftime comparisons",
          "largest score discrepancy", float(error))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("root", "warehouse", "events", "output"):
        parser.add_argument("--" + name, type=Path, required=True)
    verify(**vars(parser.parse_args()))
