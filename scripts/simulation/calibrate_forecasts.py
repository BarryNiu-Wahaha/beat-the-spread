"""Select on two past seasons or score a separate, locked calibration test."""
import argparse
import json
from pathlib import Path

import numpy as np
import pandas as pd

from scripts.simulation.calibration_replay import load_season, locked_map
from scripts.simulation.calibration_scores import averages, four_arm_trial, score, summarize
from scripts.simulation.path_calibration import fit_map
from scripts.simulation.roster_history import fingerprint
from scripts.warehouse.prepare_calibration import PLAN, digest


def read_cases(root, stage):
    dev = root / "dev"
    panel = root / "test" if stage == "test" else dev
    season = PLAN[stage]
    expected = load_season(panel, season)
    with np.load(root / f"{stage}.npz", allow_pickle=False) as pack:
        if (int(pack["season"]) != season or str(pack["protocol"]) != fingerprint(PLAN)
                or str(pack["dev"]) != digest(dev / "inputs.json")
                or str(pack["inputs"]) != digest(panel / "inputs.json")):
            raise ValueError("Panel, inputs or protocol mismatch")
        fields = ["game_id", "checkpoint", "seq", "arm", "pace", "paths", "actual"]
        arrays = [pack[name] for name in fields]
    cases = [dict(zip(fields, row, strict=True)) for row in zip(*arrays, strict=True)]
    keys = {(r["game_id"], r["checkpoint"], r["arm"]) for r in cases}
    required = {(g, k, "A") for g in expected.game_id.unique() for k in PLAN["checkpoints"]}
    if stage == "test":
        required.update((g, "q3_open", "C") for g in expected.game_id.unique())
    if keys != required or len(keys) != len(cases):
        raise ValueError("Incomplete or duplicate cases")
    for case in cases:
        if case["paths"].shape != (PLAN["paths"], 2) or case["actual"].shape != (2,):
            raise ValueError("Unexpected path budget or labels")
    return cases


def write_json(file, data):
    with file.open("x", encoding="utf-8") as fp:
        json.dump(data, fp, indent=2, allow_nan=False)
        fp.write("\n")


def select(root, output):
    training = read_cases(root, "fit")
    validation = read_cases(root, "validation")
    ids = {c["game_id"] for c in training}
    if ids.intersection(c["game_id"] for c in validation):
        raise ValueError("Split overlap")
    base = score(validation)
    reference = averages(base)
    rows = [dict(method="identity", **reference, passes=False)]
    for name in PLAN["candidates"]:
        mapping = fit_map(training, name)
        result = averages(score(validation, mapping))
        passed = (result["joint_crps"] < reference["joint_crps"]
                  and result["coverage_gap"] < reference["coverage_gap"])
        rows.append(dict(method=name, **result, passes=passed))
    eligible = [row for row in rows[1:] if row["passes"]]
    best = min(eligible or rows[1:], key=lambda r: (r["joint_crps"], r["method"]))
    method = best["method"]
    validate = score(validation, fit_map(training, method))
    report = summarize(dict(A=base, B=validate), [("B", "A")])
    # Refit the chosen mapping once on both complete pre-test seasons.
    mapping = fit_map(training + validation, method)
    lock = dict(version=PLAN["version"], protocol=fingerprint(PLAN), method=method,
                development=digest(root / "dev/inputs.json"), passed_validation=bool(eligible),
                fit_games=len(ids), validation_games=report["games"], mapping=mapping,
                mapping_sha256=fingerprint(mapping),
                forecast_hashes={s: digest(root / f"{s}.npz") for s in ("fit", "validation")})
    output.mkdir(parents=True, exist_ok=False)
    table = pd.DataFrame(rows)
    table.to_csv(output / "candidates.csv", index=False, float_format="%.10f")
    write_json(output / "validation.json", report)
    write_json(output / "lock.json", lock)
    print(table[["method", "joint_crps", "coverage_gap", "margin_coverage80", "total_coverage80",
                 "passes"]].to_string(index=False))
    print("Selected", method, "passed", bool(eligible))


def evaluate(root, output):
    lock = locked_map(root / "dev")
    for stage, expected in lock["forecast_hashes"].items():
        if digest(root / f"{stage}.npz") != expected:
            raise ValueError("Development forecast files changed")
    mapping = lock["mapping"]
    cases = read_cases(root, "test")
    base = [r for r in cases if r["arm"] == "A"]
    arms = dict(A=score(base), B=score(base, mapping))
    test = summarize(arms, [("B", "A")])
    test.update(lock=fingerprint(lock), test_forecasts_sha256=digest(root / "test.npz"),
                test_inputs=digest(root / "test/inputs.json"), method=lock["method"])
    halftime = [r for r in base if r["checkpoint"] == "q3_open"]
    proxy = [r for r in cases if r["arm"] == "C"]
    diagnostic = four_arm_trial(halftime, proxy, [bool(r["pace"] != 1) for r in proxy], mapping)
    diagnostic.update(source="automated_first_half_pace_rule", lock=fingerprint(lock),
                      faster=sum(int(r["pace"] > 1) for r in proxy),
                      slower=sum(int(r["pace"] < 1) for r in proxy))
    output.mkdir(parents=True, exist_ok=False)
    write_json(output / "test.json", test)
    write_json(output / "automated.json", diagnostic)
    print(test["games"], "games", test["starts"], "starts")
    for key in ("joint_crps", "coverage_gap", "margin_coverage80", "total_coverage80", "brier"):
        print(key, test["means"]["A"][key], test["means"]["B"][key], test["differences"]["B_minus_A"][key])
    for key in ("C_minus_A", "D_minus_B"):
        print("Automated", key, diagnostic["differences"][key]["joint_crps"])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("select", "evaluate"))
    parser.add_argument("--root", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    (select if args.action == "select" else evaluate)(args.root, args.output)
