# Local data organization (2026-12-04)

The user requested organization of all local `data/` and explicitly authorized deleting obsolete odds data. This handoff supersedes older local source-batch paths, not their historical collection or validation results.

- Guardian batches moved to `data/collected/news/`; injury/report/transaction batches moved to `data/collected/injuries/`. Batch names and payload bytes were preserved.
- `data/raw/nba.sqlite`, `data/collected/rag_chunks/`, `data/collected/rag_mongodb/`, staging paths and `.local/` vector caches retain their application paths.
- The old migration script and `.vscode` formerly inside `data/raw/` moved to `.local/legacy-data-setup/`. No legacy script was executed.
- All 548 pre-existing files passed SHA-256 equality after moving. The pre-move checksum manifest is local at `.local/data-before-organization.csv`.
- Afterwards, the user-authorized four odds batches (nine files) were deleted from `data/collected/odds/`. No cloud data was deleted. Source material beyond odds was not deduplicated or deleted.
- Collector default output paths and the existing offline Guardian output-path assertion were updated. Future deliberate odds collection writes to `data/collected/odds/`.
- Verification: 20 targeted offline tests passed (11 Guardian, 5 merged-collector, 4 odds-collector tests); `git diff --check` passed. No provider or database calls were made by these tests.
- Pre-push review rechecked all 532 retained source/archive files against the original SHA-256 manifest, confirmed nine odds removals and all 19 inventory entries, and reran the five merged-collector tests successfully. The legacy PowerShell collector's repository-root calculation was corrected so it writes under project `data/`, not `scripts/data/`; syntax and root resolution were checked without executing collection.

Use [data/README.md](../../data/README.md), [relocations](../../data/metadata/path_relocations_2026-12-04.csv), [removals](../../data/metadata/removed_odds_2026-12-04.csv) and the dated physical inventory. Older catalogs, handoffs and paths embedded in saved payloads are preserved as historical evidence; use the map to locate their files. The data payload remains Git-ignored and must be included separately in a local ZIP. This change does not rebuild vectors, recollect data, run warehouse ETL or submit an EMR job.
