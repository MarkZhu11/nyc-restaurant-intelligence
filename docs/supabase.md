# Supabase publication

The local DuckDB pipeline remains responsible for extraction, transformation,
validation, and lineage. Supabase PostgreSQL is a publication target for the
three validated mart tables:

- `public.restaurants`
- `public.inspections`
- `public.violations`
- `public.loaded_snapshots` records committed, idempotent publications

## Connected project

- Project: `MarkZhu11's Project`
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

`sql/030_create_supabase_schema.sql` mirrors the DuckDB business constraints and
adds PostgreSQL indexes for documented analysis paths. RLS is enabled on every
table. `anon` and `authenticated` receive no table privileges or policies by
default, so the publishable key cannot read the dataset yet.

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
