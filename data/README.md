# Data directories

- `raw/` stores immutable dated source snapshots and extraction metadata.
- `staging/<snapshot_id>/` stores immutable Stage 08 Parquet outputs: standardized
  source rows, three clean entities, quality issues, quarantine, reconciliation, and manifest.
- `processed/` stores the generated local DuckDB database; Stage 09 writes
  `nyc_restaurant_inspections.duckdb` here and Stage 10 opens it read-only for Validation.
  The Market Trend MVP also writes the derived, idempotent `market_trends.duckdb` here.
- `enrichment/raw/YYYY-MM-DD/<run_id>/` stores an immutable NTA, tract crosswalk,
  Dining Out, and optional ACS source bundle with hashes and source revisions.
- `enrichment/staging/<run_id>/` stores the validated reference, bridge, matching,
  and NTA KPI Parquet artifacts plus their manifest and coverage report.
- `attention/raw/<snapshot_id>/` stores immutable RSS metadata and official-menu
  hash/presence snapshots. It stores titles, URLs, dates and short summaries, not full articles.
- `attention/staging/` is reserved for replayable normalized attention artifacts.
- `discovery/raw/<snapshot_id>/` stores immutable, topic-agnostic general-feed snapshots,
  source-run completeness, sampling-frame hashes, and exact document-duplicate clusters.
- `discovery/history/<backfill_id>/<week_start>/` stores real, independent weekly
  general-frame article metadata. The verified bundle uses Google News RSS; an
  optional GDELT adapter is retained for experiments. It never copies a current
  week into historical weeks.
- `discovery/staging/` is reserved for replayable candidate, event-cluster, weekly-metric,
  and evaluation artifacts. Discovery snapshots never store full article bodies.

- `public_context/raw/YYYY-MM-DD/<run_id>/` stores the immutable Stage 17 bundle: 311 food
  complaints, SLA licenses, NYS taxable sales, City Record rule notices, Federal Register
  documents and (with a token) NYC Council matters, with hashes and exact queries.
- `public_context/staging/<run_id>/` stores the normalized policy, complaint, license and sales
  Parquet artifacts, their restaurant links, and `public_context_manifest.json`.

Stage 11 `python -m src.pipeline` connects these layers. It can reuse only a fully revalidated
Snapshot-scoped Staging output; Load remains transactional and idempotent.

`python -m src.market_trends` validates the latest enrichment source hashes, then writes local
evidence, observation, snapshot, evidence-link, and Trend Card tables. It does not use benchmark
fixtures as production evidence.

`python -m src.attention_signals --extract` fetches configured public RSS and official menu
pages. Running without `--extract` replays the latest hash-validated local attention snapshot.

`python -m src.candidate_weekly_metrics --extract` fetches the stable general-feed sampling
frame without a `trend_id`, extracts and ranks review candidates, and writes
`reports/trend_discovery.json`. Discovery Score is not a validated-trend claim.

Generated data files are excluded from Git. Only `.gitkeep` placeholders are versioned.
