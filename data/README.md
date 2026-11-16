# Data directories

- `raw/` stores immutable dated source snapshots and extraction metadata.
- `staging/<snapshot_id>/` stores immutable Stage 08 Parquet outputs: standardized
  source rows, three clean entities, quality issues, quarantine, reconciliation, and manifest.
- `processed/` stores the generated local DuckDB database; Stage 09 writes
  `nyc_restaurant_inspections.duckdb` here and Stage 10 opens it read-only for Validation.
- `enrichment/raw/YYYY-MM-DD/<run_id>/` stores an immutable NTA, tract crosswalk,
  Dining Out, and optional ACS source bundle with hashes and source revisions.
- `enrichment/staging/<run_id>/` stores the validated reference, bridge, matching,
  and NTA KPI Parquet artifacts plus their manifest and coverage report.

Stage 11 `python -m src.pipeline` connects these layers. It can reuse only a fully revalidated
Snapshot-scoped Staging output; Load remains transactional and idempotent.

Generated data files are excluded from Git. Only `.gitkeep` placeholders are versioned.
