# Supabase publication

The local DuckDB pipeline remains responsible for extraction, transformation,
validation, and lineage. Supabase PostgreSQL is a publication target for the
three validated mart tables:

- `public.restaurants`
- `public.inspections`
- `public.violations`
- `public.loaded_snapshots` records committed, idempotent publications

Stage 12 adds backend-only enrichment tables for NTA 2020, tract crosswalk,
ACS, restaurant geography, Dining Out matches, NTA KPIs, and the
`public.loaded_enrichments` commit marker.

The Market Trend MVP publishes four additional backend-only tables in
`sql/050_create_market_trend_schema.sql`: source documents, signal observations,
trend snapshots, and snapshot-to-document evidence links. The matching migration
and has been pushed to the connected project.
`sql/051_refine_market_trend_validity.sql` and its matching forward migration refine that
contract with supply-scoped stage names, `active_license_density_percentile`, separated
confidence fields, and unknown-demand opportunity gating.

## Connected project

- Project: set in `config/deployment.json` (`supabase_url`); change it with
  `make configure` (see [HANDOFF.md](HANDOFF.md))
- Region: `us-east-1`
- API URL: `https://imxisobtuataudxfpuyf.supabase.co`

The project URL and publishable key may be used by a future frontend. Database
passwords, secret keys, service-role keys, and full connection strings must stay
in the ignored local `.env` file or a deployment secret manager.

## Database connection

Open the project's **Connect** dialog in Supabase and copy a PostgreSQL
connection string into `SUPABASE_DB_URL` in `.env`.

The application loads the project-root `.env` without overriding variables
already supplied by the shell or deployment environment.

- Use the direct connection for long-lived IPv6-capable workers.
- Use the shared pooler's session mode on IPv4-only networks.
- Keep `sslmode=require` enabled.
- The publisher disables prepared statements so it also remains compatible with
  transaction-mode pooling, although session mode is preferred for this bulk job.

## Schema and security

`sql/030_create_supabase_schema.sql` mirrors the DuckDB business constraints.
`sql/040_create_enrichment_schema.sql` and `sql/041_harden_enrichment_access_and_indexes.sql`
add Stage 12 tables, foreign-key indexes, and access hardening.
`sql/050_create_market_trend_schema.sql` adds the Market Trend contract. RLS is enabled
on every table. `anon` and `authenticated` receive no table privileges or
policies by default, so the publishable key cannot read the dataset yet.
`sql/051_refine_market_trend_validity.sql` adds safety semantics.
`sql/052_create_market_trend_serving.sql` adds the private publication table and
security-invoker serving view; `sql/053_restrict_market_trend_serving_view.sql`
reasserts SELECT-only browser grants after automatic DDL grants.
`sql/054_index_market_trend_load_marker_card.sql` covers the publication-marker
foreign key identified by the Supabase performance advisor.
`sql/055_create_weekly_multi_trend_platform.sql` adds the trend registry, immutable
weekly run metadata, weekly card fields, and catalog/latest/history/evidence views.
`sql/056_restrict_weekly_trend_api_views.sql` limits all four browser views to
SELECT. The dashboard uses the public publishable key; RLS and explicit grants,
not key secrecy, enforce the read-only contract.

Trend Discovery adds two production migrations. The platform migration adds
backend-only source-run, candidate, alias, mention, event-cluster, weekly metric,
evaluation, promotion-log, and candidate-card tables. The serving migration adds
`trend_discovery_latest_api` and `trend_discovery_history_api` as
security-invoker, SELECT-only views. A production-target dry-run listed exactly
these two files, and both were applied on 2026-11-18 after authorization. The
first immutable run and a 12-week historical general frame are published. The
read-only audit is `make audit-trend-discovery`; its credential-free result is
`reports/supabase_trend_discovery_audit.json`.

Publish with `make publish-market-trends`. Raw tables remain unreadable to
`anon` and `authenticated`; only reviewed cards are visible through
`public.market_trend_cards_api`.

For a future Discovery publication after the schema is present:

```bash
./node_modules/.bin/supabase db push --dry-run --remote
./node_modules/.bin/supabase db push --remote
make publish-trend-discovery
```

Do not apply future migrations as part of local validation or Dashboard
deployment; every new forward migration requires a new dry-run and authorization.

Before exposing data to a browser, add the minimum required grants and explicit
RLS policies. Never place a service-role or secret key in frontend code.

The version-controlled Supabase baseline is in `supabase/migrations/`. For a
future schema change:

```bash
./node_modules/.bin/supabase migration new descriptive_change_name
# Edit the generated migration and review it.
./node_modules/.bin/supabase db push --remote --dry-run
./node_modules/.bin/supabase db push --remote
./node_modules/.bin/supabase migration list --remote
```

Always review the dry run first. Do not edit an already-applied migration; add a
new forward migration instead.

## Publish a validated snapshot

Install dependencies, populate the ignored `.env`, then verify the remote
database using a credential-safe, read-only check:

```bash
make check-supabase
```

This reports the PostgreSQL version, published row counts, RLS state, and
foreign-key integrity without printing the connection string.

Publish a validated snapshot with:

```bash
make publish-supabase
```

The publisher:

1. Revalidates every Transform artifact against its manifest and reconciliation.
2. Refuses outputs with errors, quarantine rows, hash mismatches, or failed gates.
3. Uses PostgreSQL `COPY` in one transaction, in parent-to-child order.
4. Verifies row counts, primary/candidate keys, and foreign-key integrity.
5. Writes `loaded_snapshots` only in the same committed transaction.
6. Treats an identical existing snapshot as an idempotent verification run.

The report at `reports/supabase_publish_report.json` contains counts and
fingerprints only; it never contains the database URL or credentials.

## Publish enrichment

After `make enrichment` or the explicit partial command
`make enrichment-geography`, publish with:

```bash
make publish-enrichment
```

The enrichment publisher validates source/artifact hashes and row counts, copies
seven tables in foreign-key order, checks four orphan metrics, and writes
`loaded_enrichments` in the same transaction. An identical second run only
verifies the committed data. Its credential-safe report is
`reports/supabase_enrichment_publish_report.json`.
