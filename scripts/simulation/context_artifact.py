"""Export the locked sampling pools as portable Parquet, without source game IDs."""
import argparse
import hashlib
import json
from pathlib import Path

import numpy as np
import pyarrow as pa
import pyarrow.parquet as pq

from scripts.simulation.context_data import OUTCOMES, read_split
from scripts.simulation.context_knn import BINS, ContextIndex
from scripts.simulation.evaluate_context import validate_lock

LOCK = Path(__file__).resolve().parents[2] / "data/metadata/context_knn_v2_lock.json"


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def export(index, lock, destination, *, extra_fields=()):
    destination.mkdir(parents=True, exist_ok=False)
    ids = np.concatenate(list(index.cells.values()))
    cell_ids = np.repeat(np.arange(len(index.cells), dtype=np.int32),
                         [len(group) for group in index.cells.values()])
    table = pa.table({"cell": cell_ids, "mass": index.mass[ids],
                      **{col: [index.outcomes[i][col] for i in ids] for col in [*OUTCOMES, *extra_fields]}})
    pool = destination / "pool.parquet"
    pq.write_table(table, pool, compression="zstd")
    metadata = {
        "version": lock["version"], "training_sha256": lock["training_sha256"],
        "selected": lock["selected"], "pool_sha256": digest(pool),
        "rows": len(ids), "cells": list(index.cells),
        "profiles": [[name, int(value), ratio.tolist()]
                     for (name, value), ratio in sorted(index.profiles.items())],
    }
    (destination / "manifest.json").write_text(json.dumps(metadata, allow_nan=False), encoding="utf-8")
    return metadata


def load_index(directory, lock, *, extra_fields=()):
    metadata = json.loads((directory / "manifest.json").read_text(encoding="utf-8"))
    pool = directory / "pool.parquet"
    if (any(metadata[key] != lock[key] for key in ("version", "training_sha256", "selected"))
            or digest(pool) != metadata["pool_sha256"]):
        raise ValueError("Context artifact differs from lock or recorded checksum")
    table = pq.ParquetFile(pool).read().to_pandas()
    cells = [tuple(key) for key in metadata["cells"]]
    if (len(table) != metadata["rows"] or len(cells) != lock["eligible_cells"]
            or set(table.cell) != set(range(len(cells)))):
        raise ValueError("Unexpected context pool dimensions")
    profiles = {(name, value): np.asarray(ratio, dtype=float)
                for name, value, ratio in metadata["profiles"]}
    if not profiles or any(values.shape != (BINS,) or not np.all(np.isfinite(values) & (values > 0))
                           for values in profiles.values()):
        raise ValueError("Invalid context profiles")
    index = ContextIndex(table, saved=(cells, profiles))
    for name in extra_fields:
        if name not in table or not table[name].isin([0, 1]).all():
            raise ValueError(f"Missing or invalid binary outcome: {name}")
        for outcome, flag in zip(index.outcomes, table[name], strict=True):
            outcome[name] = int(flag)
    return index


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--warehouse", required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    lock = json.loads(LOCK.read_text(encoding="utf-8"))
    training, _ = read_split(args.warehouse, "train")
    validate_lock(lock, training)
    index = ContextIndex(training)
    metadata = export(index, lock, args.output)
    restored = load_index(args.output, lock)
    if restored.support != index.support:
        raise ValueError("Reloaded support changed")
    print("Cells:", len(restored.cells), "rows:", metadata["rows"], "SHA256:", metadata["pool_sha256"])


if __name__ == "__main__":
    main()
