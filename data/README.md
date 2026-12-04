# Local project data

Updated 2026-12-04. Start here when exploring the local project or preparing the course ZIP. GitHub includes this guide and metadata; the actual datasets are supplied separately.

```text
data/
  raw/
    nba.sqlite                  Original NBA database; preserve unchanged
    .complete/                  Upstream download/version marker
  staging/
    injury_reports/             Three early web-extracted report texts
    news/                       Early news seed file
  collected/
    news/                       Guardian source batches, grouped by date
    injuries/                   Official PDFs/text, summaries, transactions
    rag_chunks/                 Current chunks and parent-child experiment
    rag_mongodb/                Prepared Atlas document/chunk exports
  metadata/                     Catalogs, schema, inventory, path changes
```

## Start with these files

| Purpose | Local path | How it is used |
| --- | --- | --- |
| Original structured data | `raw/nba.sqlite` | NBA play-by-play, games, players and teams. Source: Kaggle `wyattowalsh/basketball`, version 238 according to the saved download marker. About 2.35 GB; migration/inspection scripts are under `scripts/data_ingestion/`. |
| RAG input | `collected/rag_chunks/chunks.jsonl` | 12,762 passages from the current 2,100-document corpus; read by `research_vector_index.py`. |
| Atlas exports | `collected/rag_mongodb/research_documents.jsonl`, `research_chunks.jsonl` | Versioned source records and traceable passages. These are prepared exports, not a live view of Atlas. |
| Chunking experiment | `collected/rag_chunks/parent_child_80_16.jsonl` | Alternative child windows; not the current indexed corpus. |
| Current physical inventory | `metadata/local_inventory_2026-12-04.csv` | Batch locations, file counts and bytes after organization and odds removal. |

## Source batches

`collected/news/` keeps every Guardian batch name and date range. The 2015–2019, 2020–2023 and 2023–2026 body batches supplied the current indexed news corpus. Earlier pre-2015 and pre-tag collections are additional source material. A file on disk is not automatically included in the current vector index. API pages, normalized documents and status logs remain together in each batch; overlapping source captures are preserved as provenance.

`collected/injuries/` contains:

- `rag_2026_11/`: the November 2026 report/corpus batch, including PDFs and extracted records.
- `replay_2020_2023/`: sampled historical reports and extracted text.
- `injury_2015_2019/`: factual source summaries and acquisition records.
- `historical_injury_transactions/`: historical injury-list/return transaction data; not included in the current indexed corpus.
- `injury_news_2026-11-17/`: the early sample, mappings, download queue and acquisition logs.

## What changed

Source batches were grouped under `news/` and `injuries/`. The running application's SQLite and RAG paths were preserved. Collector defaults now write to these categories. For old handoffs, logs or embedded source paths, consult [the old-to-new path map](metadata/path_relocations_2026-12-04.csv); original batch payloads were not rewritten. Explicit `--resume` / `--import-file` arguments must use the new paths.

At the user's request, **all four local odds batches (nine files) were deleted** after organization. [The removal list](metadata/removed_odds_2026-12-04.csv) records their names and sizes. Older catalogs describe these files historically; they are no longer supplied in the ZIP. Odds collectors remain available and will recreate `collected/odds/` only if intentionally run. No Atlas/S3 data was deleted.

The legacy migration script and editor settings formerly inside `raw/` were preserved in `.local/legacy-data-setup/`. Use the maintained script in `scripts/data_ingestion/`; exclude `.local/` from the submission archive.

## Packaging and storage

Include this `data/` directory in the local course ZIP to supply SQLite and research data. A Git checkout or `git archive` omits the ignored datasets. Preserve paths relative to the project root. Existing metadata catalogs and hashes from 2026-11-19 remain historical snapshots; the dated inventory and relocation/removal lists describe the current layout.

The S3 warehouse and saved simulation model live in AWS, while Qdrant and embedding caches live under `.local/`. They are not copies inside `data/`; use the reproduction instructions to rebuild or retrieve them.
