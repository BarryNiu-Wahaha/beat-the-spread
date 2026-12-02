"""Build a local child index for retrieval against the existing RAG parent passages."""

import json
import re
from collections import Counter
from pathlib import Path
from uuid import UUID, uuid5

ROOT = Path(__file__).resolve().parents[1] / "data" / "collected"
MAX_WORDS = 80
OVERLAP = 16


def child_spans(text):
    """Return character spans of balanced windows, with no short trailing fragment."""
    words = list(re.finditer(r"\S+", text))
    if not words:
        raise ValueError("Empty parent passage")
    count = len(words)
    stride = MAX_WORDS - OVERLAP
    windows = 1 + (max(0, count - MAX_WORDS) + stride - 1) // stride
    total = count + (windows - 1) * OVERLAP
    width, remainder = divmod(total, windows)
    start = 0
    for index in range(windows):
        stop = start + width + int(index < remainder)
        yield words[start].start(), words[stop - 1].end()
        start = stop - OVERLAP


def main():
    parents_path = ROOT / "rag_chunks" / "chunks.jsonl"
    atlas_path = ROOT / "rag_mongodb" / "research_chunks.jsonl"
    output = ROOT / "rag_chunks" / "parent_child_80_16.jsonl"
    with atlas_path.open(encoding="utf-8") as stream:
        versions = {}
        for line in stream:
            row = json.loads(line)
            versions[row["_id"]] = row["document_version_id"]

    temporary = output.with_suffix(".tmp")
    totals = Counter()
    with parents_path.open(encoding="utf-8") as parents, temporary.open("w", encoding="utf-8") as children:
        for line in parents:
            parent = json.loads(line)
            parent_id = parent["id"]
            version = versions.pop(parent_id)
            for index, (start, stop) in enumerate(child_spans(parent["text"])):
                child = {key: parent[key] for key in (
                    "doc_id", "revision", "source", "document_type", "published_at_utc",
                    "url", "title", "page",
                )}
                child.update(
                    id=str(uuid5(UUID(parent_id), f"parent-child-80-16:{start}:{stop}")),
                    parent_chunk_id=parent_id,
                    document_version_id=version,
                    child_index=index,
                    start_char=start,
                    end_char=stop,
                    text=parent["text"][start:stop],
                )
                children.write(json.dumps(child, ensure_ascii=False) + "\n")
                totals[parent["document_type"]] += 1
    if versions:
        raise ValueError("Some Atlas export parents are missing from the baseline")
    temporary.replace(output)
    print(dict(totals), "total", sum(totals.values()))


if __name__ == "__main__":
    main()
