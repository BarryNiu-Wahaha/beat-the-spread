"""Build and query the local Qdrant index for the Atlas-verified RAG corpus."""

import argparse
from contextlib import closing
from datetime import datetime
import hashlib
import json
from pathlib import Path
import time

import numpy as np
from qdrant_client import QdrantClient, models
from tokenizers import Tokenizer

ROOT = Path(__file__).resolve().parents[1]
CORPUS = ROOT / "data/collected/rag_chunks/chunks.jsonl"
MODEL = ROOT / ".local/bge-m3-int8"
DATABASE = ROOT / ".local/qdrant-research"
REVISION = "4de13258303883538bd53b696b452bf8099f0858"
GRAPH = "onnx/sentence_transformers_int8.onnx"


def encoder():
    if not (MODEL / GRAPH).is_file():
        from huggingface_hub import snapshot_download
        snapshot_download("Xenova/bge-m3", revision=REVISION, local_dir=MODEL,
                          allow_patterns=[GRAPH, "tokenizer.json", "tokenizer_config.json",
                                          "special_tokens_map.json", "config.json"])
    tokenizer = Tokenizer.from_file(str(MODEL / "tokenizer.json"))
    tokenizer.no_truncation()
    tokenizer.enable_padding(pad_id=1, pad_token="<pad>", pad_to_multiple_of=32)
    import onnxruntime as ort
    options = ort.SessionOptions()
    options.intra_op_num_threads = 6
    model = ort.InferenceSession(str(MODEL / GRAPH), options, providers=["CPUExecutionProvider"])

    def encode(texts):
        tokens = tokenizer.encode_batch(texts)
        ids = np.array([t.ids for t in tokens], dtype=np.int64)
        if ids.shape[1] > 8192:
            raise ValueError("Input exceeds the model context")
        mask = np.array([t.attention_mask for t in tokens], dtype=np.int64)
        vectors = np.asarray(model.run(["sentence_embedding"], {"input_ids": ids, "attention_mask": mask})[0], dtype=np.float32)
        norms = np.linalg.norm(vectors, axis=1, keepdims=True)
        if vectors.shape != (len(texts), 1024) or not np.isfinite(norms).all() or (norms == 0).any():
            raise ValueError("Invalid embedding output")
        return vectors / norms
    return encode


def timestamp(value):
    date = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if date.utcoffset() is None:
        raise ValueError("Use a timestamp with an explicit timezone")
    return date.timestamp()


def build(client, name, encode, batch_size):
    records = [json.loads(line) for line in CORPUS.read_text(encoding="utf-8").splitlines()]
    if not client.collection_exists(name):
        client.create_collection(name, vectors_config=models.VectorParams(size=1024, distance=models.Distance.COSINE))
    if len({row["id"] for row in records}) != len(records):
        raise ValueError("Duplicate chunk IDs")
    pending = []
    for start in range(0, len(records), 256):
        batch = records[start:start + 256]
        saved = client.retrieve(name, [r["id"] for r in batch], with_payload=False, with_vectors=False)
        existing = {p.id for p in saved}
        pending.extend(r for r in batch if r["id"] not in existing)
    pending.sort(key=lambda r: len(r["text"]))
    done = len(records) - len(pending)
    print(f"{name}: {done}/{len(records)} already stored", flush=True)
    last = time.monotonic()
    for start in range(0, len(pending), batch_size):
        batch = pending[start:start + batch_size]
        vectors = encode([r["text"] for r in batch])
        points = []
        for row, vector in zip(batch, vectors):
            payload = {k: v for k, v in row.items() if k != "id"}
            payload["published_epoch"] = timestamp(row["published_at_utc"])
            points.append(models.PointStruct(id=row["id"], vector=vector.tolist(), payload=payload))
        client.upsert(name, points, wait=True)
        done += len(points)
        if time.monotonic() - last >= 45 or done == len(records):
            print(f"stored {done}/{len(records)}", flush=True)
            last = time.monotonic()
    if client.count(name, exact=True).count != len(records):
        raise ValueError("Collection count mismatch")
    print("Complete", flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)

    commands = parser.add_subparsers(dest="command", required=True)
    b = commands.add_parser("build")
    b.add_argument("--batch-size", type=int, default=12)
    q = commands.add_parser("query")
    q.add_argument("question")
    q.add_argument("--as-of", required=True)
    q.add_argument("--type", choices=["news", "injury_report", "injury_source_summary"])
    q.add_argument("--top", type=int, default=5)
    args = parser.parse_args()
    corpus_hash = hashlib.sha256(CORPUS.read_bytes()).hexdigest()[:12]
    name = f"nba_a_bgem3_int8_{REVISION[:8]}_{corpus_hash}"
    encode = encoder()
    with closing(QdrantClient(path=str(DATABASE))) as client:
        if args.command == "build":
            if args.batch_size < 1:
                parser.error("batch size must be positive")
            build(client, name, encode, args.batch_size)
        else:
            if not client.collection_exists(name):
                parser.error("Build the index first")
            with CORPUS.open(encoding="utf-8") as source:
                expected_count = sum(1 for line in source if line.strip())
            if client.count(name, exact=True).count != expected_count:
                parser.error("Index incomplete. Resume build before querying.")
            must = [models.FieldCondition(key="published_epoch", range=models.Range(lte=timestamp(args.as_of)))]
            if args.type:
                must.append(models.FieldCondition(key="document_type", match=models.MatchValue(value=args.type)))
            hits = client.query_points(name, query=encode([args.question])[0].tolist(),
                                       query_filter=models.Filter(must=must), limit=args.top).points
            for hit in hits:
                print(json.dumps(dict(chunk_id=hit.id, score=hit.score, **hit.payload), ensure_ascii=True))


if __name__ == "__main__":
    main()
