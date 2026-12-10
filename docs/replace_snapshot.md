# Replacing the restaurant snapshot (free-plan safe)

The Supabase free plan allows 0.5 GB. One DOHMH snapshot with everything built on it takes about
400 MB (December 2026: violations 214 MB, inspections 61 MB, 311 complaints and matches 59 MB,
outdoor candidates 31 MB, the rest under 15 MB each). A second snapshot does not fit next to it,
so a new snapshot **replaces** the old one instead of being added. `src/replace_snapshot.py`
does that swap.

## What it does

1. **Preflight, read-only.** Validates the new Transform output, the enrichment built on that
   snapshot and (optionally) the 311 build matched to it, and checks that they all name the same
   snapshot id. Reads the database size and the size of every table that will be emptied, and
   projects the size afterwards (cleared space × row growth, never assuming it shrinks). Stops if
   the projection is over 470 MB (`--limit-mb`).
2. **Clear, one transaction.** `TRUNCATE ... RESTRICT` on every snapshot-scoped table
   (`REPLACE_TABLES`: core tables, enrichment tables, 311 tables, the two serving marts and the
   retired trend tables that reference restaurants). TRUNCATE gives the space back at commit, so
   no VACUUM is needed and the database never holds two snapshots. RESTRICT means that if some
   other table still references one of them, the transaction fails and nothing is emptied. It
   also refuses to run unless `--confirm-replace` names the snapshot that is loaded now.
3. **Load.** The existing loaders run in their own transactions: core snapshot
   (`publish_supabase`), enrichment (`publish_enrichment`), 311 build (`publish_complaints_311`),
   then both serving marts are refreshed (`refresh_serving_marts`).

Between step 2 and the end of step 3 the site has no restaurant data (a few minutes). If a load
step fails, the message says so; fix the cause and run the same command with `--resume`, which
skips the clear step. Each loader skips what it already published.

`tests/test_replace_snapshot.py` runs every migration on Postgres and fails if a table with a
foreign-key path to `restaurants` or `loaded_snapshots` is missing from `REPLACE_TABLES`, so a
future migration cannot silently block or break the swap.

## Runbook

Run on a machine that can reach the NYC data hosts and Supabase (the Mac, not a cloud
session), with `SUPABASE_DB_URL` set.

```bash
# 1. Build everything for the new snapshot locally (nothing touches Supabase yet).
make pipeline                       # or: python -m src.pipeline --extract
python -m src.enrichment --extract --restaurant-transform data/staging/<new_snapshot>
make complaints-311 SNAPSHOT=<new_snapshot> ENRICHMENT=<new_enrichment_id>   # optional

# 2. Dry run: validates, shows sizes and the projection, changes nothing.
python -m src.replace_snapshot \
  --transform-dir data/staging/<new_snapshot> \
  --enrichment-dir data/enrichment/staging/<new_enrichment_id> \
  --complaints-build data/enrichment/staging/complaints_311/<run>__<new_snapshot> \
  --confirm-replace <loaded_snapshot_id> --dry-run

# 3. The swap: the same command without --dry-run.
# 4. If it stopped during loading: the same command with --resume instead of --confirm-replace.
```

`make replace-snapshot ARGS="..."` runs the same module. The report is written to
`reports/replace_snapshot_report.json`.

Without a 311 build the triage list shows no complaint context until one is published with
`make publish-complaints-311`. Neighborhood Opportunity and the XGBoost risk model keep their own
run tables keyed by snapshot id; if they are deployed, republish them after a swap.
