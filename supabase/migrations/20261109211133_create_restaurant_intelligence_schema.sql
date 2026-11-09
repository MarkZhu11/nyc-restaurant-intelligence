-- PostgreSQL/Supabase publication schema for the validated restaurant mart.
-- The local DuckDB pipeline remains the system of record for transformation and
-- validation. These tables receive only load-eligible snapshot outputs.

create table if not exists public.restaurants (
    snapshot_id text not null,
    camis text not null,
    dba text,
    boro text,
    building text,
    street text,
    zipcode text,
    phone text,
    cuisine_description text,
    latitude double precision,
    longitude double precision,
    community_board integer,
    council_district integer,
    census_tract text,
    bin text,
    bbl text,
    nta text,
    location_wkt text,
    record_date date,
    not_yet_inspected boolean not null default false,
    has_data_quality_warning boolean not null default false,
    source_row_count bigint not null,
    constraint restaurants_pkey primary key (snapshot_id, camis),
    constraint restaurants_snapshot_id_nonempty check (length(trim(snapshot_id)) > 0),
    constraint restaurants_camis_nonempty check (length(trim(camis)) > 0),
    constraint restaurants_source_row_count_positive check (source_row_count >= 1)
);

create table if not exists public.inspections (
    snapshot_id text not null,
    inspection_id text not null,
    camis text not null,
    inspection_date date not null,
    inspection_type text not null,
    action text,
    score integer,
    grade text,
    grade_date date,
    record_date date,
    inspection_status text not null,
    has_violations boolean not null,
    missing_violation_code boolean not null default false,
    has_data_quality_warning boolean not null default false,
    source_row_count bigint not null,
    constraint inspections_pkey primary key (snapshot_id, inspection_id),
    constraint inspections_candidate_key unique (
        snapshot_id,
        camis,
        inspection_date,
        inspection_type
    ),
    constraint inspections_restaurant_fkey foreign key (snapshot_id, camis)
        references public.restaurants (snapshot_id, camis),
    constraint inspections_snapshot_id_nonempty check (length(trim(snapshot_id)) > 0),
    constraint inspections_id_nonempty check (length(trim(inspection_id)) > 0),
    constraint inspections_camis_nonempty check (length(trim(camis)) > 0),
    constraint inspections_type_nonempty check (length(trim(inspection_type)) > 0),
    constraint inspections_real_date check (inspection_date <> date '1900-01-01'),
    constraint inspections_status_allowed check (
        inspection_status in (
            'violations_cited',
            'no_violations',
            'reopened',
            'closed',
            'reclosed',
            'cited_missing_code',
            'unknown'
        )
    ),
    constraint inspections_violation_flags_consistent check (
        not (has_violations and missing_violation_code)
    ),
    constraint inspections_source_row_count_positive check (source_row_count >= 1)
);

create table if not exists public.violations (
    snapshot_id text not null,
    violation_id text not null,
    inspection_id text not null,
    violation_code text not null,
    violation_description text,
    critical_flag text,
    source_row_hash text not null,
    source_row_count bigint not null,
    is_exact_duplicate_group boolean not null default false,
    has_data_quality_warning boolean not null default false,
    constraint violations_pkey primary key (snapshot_id, violation_id),
    constraint violations_candidate_key unique (
        snapshot_id,
        inspection_id,
        violation_code
    ),
    constraint violations_inspection_fkey foreign key (snapshot_id, inspection_id)
        references public.inspections (snapshot_id, inspection_id),
    constraint violations_snapshot_id_nonempty check (length(trim(snapshot_id)) > 0),
    constraint violations_id_nonempty check (length(trim(violation_id)) > 0),
    constraint violations_inspection_id_nonempty check (length(trim(inspection_id)) > 0),
    constraint violations_code_nonempty check (length(trim(violation_code)) > 0),
    constraint violations_source_hash_length check (length(source_row_hash) = 64),
    constraint violations_source_row_count_positive check (source_row_count >= 1),
    constraint violations_duplicate_flag_consistent check (
        is_exact_duplicate_group = (source_row_count > 1)
    )
);

create table if not exists public.loaded_snapshots (
    snapshot_id text primary key,
    source_sha256 text not null,
    transform_version integer not null,
    transform_fingerprint text not null unique,
    transform_manifest_sha256 text not null,
    restaurants_rows bigint not null,
    inspections_rows bigint not null,
    violations_rows bigint not null,
    loaded_at_utc timestamptz not null default now(),
    constraint loaded_snapshots_source_hash_length check (length(source_sha256) = 64),
    constraint loaded_snapshots_fingerprint_length check (length(transform_fingerprint) = 64),
    constraint loaded_snapshots_manifest_hash_length check (
        length(transform_manifest_sha256) = 64
    ),
    constraint loaded_snapshots_restaurants_rows_nonnegative check (restaurants_rows >= 0),
    constraint loaded_snapshots_inspections_rows_nonnegative check (inspections_rows >= 0),
    constraint loaded_snapshots_violations_rows_nonnegative check (violations_rows >= 0)
);

-- The candidate-key indexes also cover both composite foreign keys. These
-- additional indexes match the documented dashboard and analysis access paths.
create index if not exists restaurants_snapshot_boro_idx
    on public.restaurants (snapshot_id, boro);
create index if not exists restaurants_snapshot_cuisine_idx
    on public.restaurants (snapshot_id, cuisine_description);
create index if not exists inspections_snapshot_date_idx
    on public.inspections (snapshot_id, inspection_date);
create index if not exists violations_snapshot_code_idx
    on public.violations (snapshot_id, violation_code);

-- Secure by default. The ETL connects as a trusted database role. Frontend
-- access can be added later with explicit grants and narrowly scoped policies.
alter table public.restaurants enable row level security;
alter table public.inspections enable row level security;
alter table public.violations enable row level security;
alter table public.loaded_snapshots enable row level security;

revoke all on table public.restaurants from anon, authenticated;
revoke all on table public.inspections from anon, authenticated;
revoke all on table public.violations from anon, authenticated;
revoke all on table public.loaded_snapshots from anon, authenticated;

comment on table public.restaurants is
    'Snapshot-scoped NYC restaurant dimension published from validated Parquet.';
comment on table public.inspections is
    'Snapshot-scoped inspection events published from validated Parquet.';
comment on table public.violations is
    'Snapshot-scoped violation citations published from validated Parquet.';
comment on table public.loaded_snapshots is
    'Committed publication markers and source fingerprints for idempotent loads.';
