"""Package the selected model and only the start-time inputs for a supported replay."""
import argparse
from hashlib import sha256
import json
from pathlib import Path

import numpy as np
import pyarrow.dataset as ds

from scripts.game_monitor.prepare_game_monitor import load_replay_snapshot
from scripts.simulation.context_artifact import digest, export, load_index
from scripts.simulation.feature_history import SPEC, read_history
from scripts.simulation.feature_model import fit, selection
from scripts.simulation.select_context import fingerprint
from scripts.warehouse.verify_possession_features import read

EXTRA = ("timeout_during",)


def replay_fingerprint(game, rows):
    columns = ("period_no", "start_event", "start_seconds_remaining", "offense_team_id", "start_type")
    inputs = [game["game_id"], game["game_date"], game["home_team_id"], game["away_team_id"],
              [[row[c] for c in columns] for row in rows]]
    return sha256(json.dumps(inputs, separators=(",", ":")).encode()).hexdigest()


def replay_features(features, game, replay):
    frame = read(features / "possession_context", ds.field("game_id") == game["game_id"],
                 ["period_no", "start_event", "seq", "start_credit", "after_timeout"])
    ordered = frame.sort_values("seq")
    keys = list(zip(ordered.period_no, ordered.start_event))
    if keys != [(r["period_no"], r["start_event"]) for r in replay]:
        raise ValueError("Replay and feature boundaries disagree")
    return ordered[["start_credit", "after_timeout"]].to_dict("records")


def load_model(directory, game, replay):
    lock = selection()
    spec = json.loads((directory / "features.json").read_text(encoding="utf-8"))
    if (spec["version"] != lock["version"] or spec["selected"] != lock["selected"]
            or spec["protocol_sha256"] != lock["protocol_sha256"]
            or spec["training_cutoff"] != SPEC["deployment_cutoff"]
            or spec["manifest_sha256"] != digest(directory / "manifest.json")
            or spec["replay_sha256"] != replay_fingerprint(game, replay)
            or len(spec["starts"]) != len(replay)):
        raise ValueError("Incompatible model, selection or replay")
    for row in spec["starts"]:
        if set(row) != {"start_credit", "after_timeout"} or any(v not in (0, 1) for v in row.values()):
            raise ValueError("Invalid start features")
    rules = spec["rules"]
    if set(rules["timeout"]) != {"0", "1"} or set(rules["ft"]) != {"-1", "0", "1"}:
        raise ValueError("Missing profile levels")
    values = [*rules["ft"].values(), *[x for v in rules["timeout"].values() for x in v]]
    if (any(len(v) != 25 for v in rules["timeout"].values())
            or not all(np.isfinite(x) and x > 0 for x in values)):
        raise ValueError("Invalid profile factors")
    return load_index(directory, spec["pool"], extra_fields=EXTRA), spec


def build(warehouse, features, cache, output):
    lock = selection(features)
    game, replay = load_replay_snapshot(cache)
    cutoff = SPEC["deployment_cutoff"]
    if game["game_date"] < cutoff:
        raise ValueError("Replay before the model cutoff")
    starts = replay_features(features, game, replay)
    training = read_history(warehouse, features, SPEC["deployment_pool"], cutoff=cutoff)
    if game["game_id"] in set(training.game_id):
        raise ValueError("Replay appeared in training")
    index, rules = fit(training)
    flags = training[["start_credit", "end_credit", "after_timeout", "timeout_during"]]
    training_hash = sha256(fingerprint(training).encode() + flags.to_numpy(dtype="uint8").tobytes()).hexdigest()
    pool = dict(version=SPEC["version"], selected=dict(k=SPEC["k"], features=SPEC["features"]),
                training_sha256=training_hash, eligible_cells=len(index.cells))
    metadata = export(index, pool, output, extra_fields=EXTRA)
    spec = dict(version=SPEC["version"], selected=lock["selected"], protocol_sha256=lock["protocol_sha256"],
                training_cutoff=cutoff, training_rows=len(training), games=int(training.game_id.nunique()),
                pool=pool, rules=rules, starts=starts, evaluation={"paths": 500},
                replay_sha256=replay_fingerprint(game, replay), manifest_sha256=digest(output / "manifest.json"))
    (output / "features.json").write_text(json.dumps(spec, allow_nan=False), encoding="utf-8")
    restored, _ = load_model(output, game, replay)
    if restored.support != index.support:
        raise ValueError("Changed historical support after export")
    for key, ids in index.cells.items():
        originals = (index.outcomes[i] for i in ids)
        copies = (restored.outcomes[i] for i in restored.cells[key])
        if not all(a == b for a, b in zip(originals, copies, strict=True)):
            raise ValueError("An exported outcome changed")
    print("Training games", spec["games"], "starts", len(training), "eligible", metadata["rows"],
          "groups", len(index.cells), "replay", len(starts))
    for name in ("pool.parquet", "manifest.json", "features.json"):
        print(name, (output / name).stat().st_size, digest(output / name))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("warehouse", "features", "cache", "output"):
        parser.add_argument("--" + name, required=True, type=Path)
    build(**vars(parser.parse_args()))


if __name__ == "__main__":
    main()
