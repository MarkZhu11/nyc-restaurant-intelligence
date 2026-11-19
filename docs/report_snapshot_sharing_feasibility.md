# Immutable Report Snapshots and Share Links — Feasibility Assessment

## Decision

Immutable snapshots and revocable share links are technically feasible with the current Supabase
stack, but they should not be added to the present public, unauthenticated application. A report may
contain a client name and analyst note, so anonymous creation would provide no reliable owner,
retention boundary, or abuse-control subject.

Sprint 5 therefore keeps customization in browser memory and does not create a database migration,
Storage bucket, public write endpoint, or share URL. The recommended next increment is an
authenticated private-snapshot MVP; public sharing follows only after ownership and retention policy
are approved.

## Snapshot contract

The canonical artifact should be immutable structured JSON, not rendered HTML and not a PDF alone.
That keeps the report reproducible, lets the renderer evolve, and preserves the exact metrics and
prose originally shown even after serving views change.

Proposed append-only record:

```sql
create table report_snapshots (
  id uuid primary key default gen_random_uuid(),
  owner_id uuid not null references auth.users(id),
  report_type text not null check (report_type in ('health', 'competitor', 'neighborhood')),
  source_snapshot_id text not null,
  source_enrichment_id text,
  data_as_of_date date not null,
  restaurant_camis text[] not null,
  customization jsonb not null,
  report_payload jsonb not null,
  content_sha256 text not null,
  schema_version text not null,
  created_at timestamptz not null default now()
);
```

`customization` contains the client name, analyst note, and enabled section IDs. `report_payload`
contains the normalized restaurant metrics, risk components, evidence rows, and deterministic
summary text that were rendered. The hash covers a canonical serialization of both objects plus the
source version identifiers. Updates should be denied; corrections create a new snapshot with a new
ID. Product policy may permit an owner to delete or administratively tombstone a snapshot, but not
silently mutate its contents.

Row Level Security should allow an authenticated user to create and read only their own snapshots.
Snapshot creation belongs behind an authenticated Edge Function that derives `owner_id` from the
verified user context, validates the report schema and size, recomputes the hash server-side, and
never accepts an arbitrary owner ID from the browser.

## Share-link contract

Sharing should be a separate revocable capability, not a public flag on the snapshot:

```sql
create table report_share_links (
  id uuid primary key default gen_random_uuid(),
  snapshot_id uuid not null references report_snapshots(id),
  created_by uuid not null references auth.users(id),
  token_hash text not null unique,
  expires_at timestamptz not null,
  revoked_at timestamptz,
  created_at timestamptz not null default now()
);
```

The service generates at least 256 random bits, stores only a cryptographic hash, and returns the raw
token once. A dedicated read-only Edge Function resolves the token, checks expiry and revocation,
applies request throttling, returns only the frozen snapshot payload, and sets a conservative cache
policy such as `Cache-Control: private, no-store`. Client name and analyst note must never appear in
the URL itself.

If server-generated PDFs are later required, they should be derived from the canonical JSON and kept
in a private Storage bucket. Viewers receive short-lived signed URLs only after share-token or owner
authorization. A PDF object is a convenience representation, not the source of truth.

## Required product and security decisions

Implementation should wait until these gates are resolved:

1. **Creator identity:** choose Supabase Auth method and define organization/team ownership if one
   analyst works for multiple customers.
2. **Retention:** set default snapshot and share-link lifetimes, deletion behavior, and backup policy.
3. **Sensitive text:** confirm whether client names and notes may include confidential commercial
   information and whether audit logging is required.
4. **Sharing policy:** define maximum expiry, manual revocation, optional passcode, and whether search
   engine indexing must be explicitly blocked.
5. **Abuse controls:** per-user creation quotas, payload-size limits, read throttles, and monitoring.
6. **Versioning:** freeze a JSON schema version and canonical hash serialization before the first
   persisted snapshot.

## Recommended delivery sequence

- **Sprint 5 — complete:** browser-only customization and print/PDF; no persistence.
- **Sprint 6A:** Supabase Auth, owner-only append-only snapshot table, schema validation, RLS tests,
  and a private “My reports” view.
- **Sprint 6B:** expiring and revocable hashed share tokens, public read endpoint, throttling, and
  security tests.
- **Later:** optional private PDF rendering/caching after the JSON snapshot contract is stable.

## Feasibility basis

Supabase Edge Functions can propagate an authenticated request context to data access governed by
RLS. Supabase Storage private buckets require authorization for downloads and support time-limited
signed URLs. Those capabilities fit the design above, but they do not replace the missing product
decisions around owner identity, retention, and public-link abuse.

References:

- <https://supabase.com/docs/guides/functions/auth-legacy-jwt>
- <https://supabase.com/docs/guides/storage/buckets/fundamentals>
