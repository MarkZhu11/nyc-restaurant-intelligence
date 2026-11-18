-- Geography, ACS, Dining Out, and NTA KPI publication schema.
-- All objects remain backend-only: RLS is enabled and client roles receive no grants.

create table if not exists public.ref_nta2020 (
    enrichment_id text not null,
    nta_code text not null,
    nta_name text,
    borough text,
    county_fips text,
    nta_type text,
    nta_abbrev text,
    cdta_code text,
    cdta_name text,
    geometry_geojson jsonb not null,
    constraint ref_nta2020_pkey primary key (enrichment_id, nta_code),
    constraint ref_nta2020_id_nonempty check (length(trim(enrichment_id)) > 0),
    constraint ref_nta2020_code_format check (nta_code ~ '^[A-Z]{2}[0-9]{4}$'),
    constraint ref_nta2020_county_format check (
        county_fips is null or county_fips ~ '^[0-9]{3}$'
    ),
    constraint ref_nta2020_geometry_type check (
        geometry_geojson ->> 'type' in ('Polygon', 'MultiPolygon')
    )
);

create table if not exists public.ref_census_tract_nta2020 (
    enrichment_id text not null,
    geoid text not null,
    county_fips text not null,
    borough_code integer not null,
    borough text not null,
    tract_code text not null,
    nta_code text not null,
    nta_type text not null,
    nta_name text not null,
    constraint ref_census_tract_nta2020_pkey primary key (enrichment_id, geoid),
    constraint ref_census_tract_nta2020_nta_fkey
        foreign key (enrichment_id, nta_code)
        references public.ref_nta2020 (enrichment_id, nta_code),
    constraint ref_census_tract_nta2020_geoid_format
        check (geoid ~ '^36[0-9]{9}$'),
    constraint ref_census_tract_nta2020_county_format
        check (county_fips ~ '^[0-9]{3}$'),
    constraint ref_census_tract_nta2020_tract_format
        check (tract_code ~ '^[0-9]{6}$'),
    constraint ref_census_tract_nta2020_borough_code
        check (borough_code between 1 and 5)
);

create table if not exists public.fact_acs_tract (
    enrichment_id text not null,
    acs_vintage integer not null,
    geoid text not null,
    name text,
    population double precision,
    population_moe double precision,
    median_household_income double precision,
    median_household_income_moe double precision,
    poverty_universe double precision,
    poverty_universe_moe double precision,
    below_poverty double precision,
    below_poverty_moe double precision,
    tenure_universe double precision,
    tenure_universe_moe double precision,
    renter_occupied double precision,
    renter_occupied_moe double precision,
    civilian_labor_force double precision,
    civilian_labor_force_moe double precision,
    unemployed double precision,
    unemployed_moe double precision,
    commute_workers double precision,
    commute_workers_moe double precision,
    public_transit_commuters double precision,
    public_transit_commuters_moe double precision,
    walk_commuters double precision,
    walk_commuters_moe double precision,
    education_25_plus double precision,
    education_25_plus_moe double precision,
    bachelors_degree double precision,
    bachelors_degree_moe double precision,
    masters_degree double precision,
    masters_degree_moe double precision,
    professional_degree double precision,
    professional_degree_moe double precision,
    doctorate_degree double precision,
    doctorate_degree_moe double precision,
    constraint fact_acs_tract_pkey primary key (enrichment_id, geoid),
    constraint fact_acs_tract_crosswalk_fkey
        foreign key (enrichment_id, geoid)
        references public.ref_census_tract_nta2020 (enrichment_id, geoid),
    constraint fact_acs_tract_vintage check (acs_vintage >= 2009),
    constraint fact_acs_tract_geoid_format check (geoid ~ '^36[0-9]{9}$')
);

create table if not exists public.bridge_restaurant_nta2020 (
    restaurant_snapshot_id text not null,
    enrichment_id text not null,
    camis text not null,
    nta_code text,
    match_status text not null,
    latitude double precision,
    longitude double precision,
    constraint bridge_restaurant_nta2020_pkey
        primary key (restaurant_snapshot_id, enrichment_id, camis),
    constraint bridge_restaurant_nta2020_restaurant_fkey
        foreign key (restaurant_snapshot_id, camis)
        references public.restaurants (snapshot_id, camis),
    constraint bridge_restaurant_nta2020_nta_fkey
        foreign key (enrichment_id, nta_code)
        references public.ref_nta2020 (enrichment_id, nta_code),
    constraint bridge_restaurant_nta2020_status check (
        match_status in (
            'matched',
            'ambiguous_boundary',
            'unmatched',
            'missing_coordinate',
            'invalid_coordinate'
        )
    )
);

create table if not exists public.dining_out_locations (
    enrichment_id text not null,
    location_id text not null,
    business_legal_name text,
    assumed_name text,
    street text,
    city text,
    borough text,
    postcode text,
    license_type text,
    license_status text,
    license_issue_date timestamp,
    license_expiration_date timestamp,
    is_active boolean not null,
    latitude double precision,
    longitude double precision,
    bin text,
    bbl text,
    nta_code text,
    nta_match_status text not null,
    constraint dining_out_locations_pkey primary key (enrichment_id, location_id),
    constraint dining_out_locations_nta_fkey
        foreign key (enrichment_id, nta_code)
        references public.ref_nta2020 (enrichment_id, nta_code),
    constraint dining_out_locations_hash check (length(location_id) = 64),
    constraint dining_out_locations_postcode check (
        postcode is null or postcode ~ '^[0-9]{5}$'
    ),
    constraint dining_out_locations_nta_status check (
        nta_match_status in (
            'source_code',
            'matched',
            'ambiguous_boundary',
            'unmatched',
            'missing_coordinate',
            'invalid_coordinate'
        )
    )
);

create table if not exists public.restaurant_dining_out_matches (
    restaurant_snapshot_id text not null,
    enrichment_id text not null,
    camis text not null,
    location_id text not null,
    match_method text not null,
    match_score double precision not null,
    name_score double precision not null,
    distance_meters double precision,
    review_status text not null,
    constraint restaurant_dining_out_matches_pkey
        primary key (restaurant_snapshot_id, enrichment_id, camis, location_id),
    constraint restaurant_dining_out_matches_restaurant_fkey
        foreign key (restaurant_snapshot_id, camis)
        references public.restaurants (snapshot_id, camis),
    constraint restaurant_dining_out_matches_location_fkey
        foreign key (enrichment_id, location_id)
        references public.dining_out_locations (enrichment_id, location_id),
    constraint restaurant_dining_out_matches_method check (
        match_method in ('bin_exact', 'bbl_exact', 'address_exact', 'proximity_name')
    ),
    constraint restaurant_dining_out_matches_score check (
        match_score between 0 and 1 and name_score between 0 and 1
    ),
    constraint restaurant_dining_out_matches_distance check (
        distance_meters is null or distance_meters >= 0
    ),
    constraint restaurant_dining_out_matches_review check (
        review_status in ('auto_accepted', 'needs_review')
    )
);

create table if not exists public.mart_nta_restaurant_kpi (
    restaurant_snapshot_id text not null,
    enrichment_id text not null,
    acs_vintage integer,
    nta_code text not null,
    nta_name text,
    nta_type text,
    population double precision,
    population_moe double precision,
    restaurant_count bigint not null,
    restaurants_per_1000_population double precision,
    inspection_count bigint not null,
    critical_inspection_rate double precision,
    grade_a_share_latest double precision,
    cuisine_hhi double precision,
    outdoor_restaurant_count bigint not null,
    outdoor_dining_penetration double precision,
    poverty_rate double precision,
    renter_share double precision,
    unemployment_rate double precision,
    public_transit_share double precision,
    walk_share double precision,
    bachelors_or_higher_share double precision,
    constraint mart_nta_restaurant_kpi_pkey
        primary key (restaurant_snapshot_id, enrichment_id, nta_code),
    constraint mart_nta_restaurant_kpi_nta_fkey
        foreign key (enrichment_id, nta_code)
        references public.ref_nta2020 (enrichment_id, nta_code),
    constraint mart_nta_restaurant_kpi_counts check (
        restaurant_count >= 0
        and inspection_count >= 0
        and outdoor_restaurant_count >= 0
    ),
    constraint mart_nta_restaurant_kpi_rates check (
        (critical_inspection_rate is null or critical_inspection_rate between 0 and 1)
        and (grade_a_share_latest is null or grade_a_share_latest between 0 and 1)
        and (cuisine_hhi is null or cuisine_hhi between 0 and 1)
        and (
            outdoor_dining_penetration is null
            or outdoor_dining_penetration between 0 and 1
        )
        and (poverty_rate is null or poverty_rate between 0 and 1)
        and (renter_share is null or renter_share between 0 and 1)
        and (unemployment_rate is null or unemployment_rate between 0 and 1)
        and (public_transit_share is null or public_transit_share between 0 and 1)
        and (walk_share is null or walk_share between 0 and 1)
        and (
            bachelors_or_higher_share is null
            or bachelors_or_higher_share between 0 and 1
        )
    )
);

create table if not exists public.loaded_enrichments (
    enrichment_id text primary key,
    restaurant_snapshot_id text not null,
    source_manifest_sha256 text not null,
    enrichment_manifest_sha256 text not null unique,
    acs_vintage integer,
    status text not null,
    nta_rows bigint not null,
    crosswalk_rows bigint not null,
    acs_rows bigint not null,
    restaurant_bridge_rows bigint not null,
    dining_out_rows bigint not null,
    dining_match_rows bigint not null,
    nta_kpi_rows bigint not null,
    loaded_at_utc timestamptz not null default now(),
    constraint loaded_enrichments_restaurant_snapshot_fkey
        foreign key (restaurant_snapshot_id)
        references public.loaded_snapshots (snapshot_id),
    constraint loaded_enrichments_source_hash check (
        length(source_manifest_sha256) = 64
    ),
    constraint loaded_enrichments_manifest_hash check (
        length(enrichment_manifest_sha256) = 64
    ),
    constraint loaded_enrichments_status check (
        status in ('geography_dining_ready', 'full_analytics_ready')
    ),
    constraint loaded_enrichments_counts check (
        nta_rows >= 0
        and crosswalk_rows >= 0
        and acs_rows >= 0
        and restaurant_bridge_rows >= 0
        and dining_out_rows >= 0
        and dining_match_rows >= 0
        and nta_kpi_rows >= 0
    )
);

create index if not exists bridge_restaurant_nta2020_nta_idx
    on public.bridge_restaurant_nta2020 (enrichment_id, nta_code);
create index if not exists ref_census_tract_nta2020_nta_idx
    on public.ref_census_tract_nta2020 (enrichment_id, nta_code);
create index if not exists dining_out_locations_nta_active_idx
    on public.dining_out_locations (enrichment_id, nta_code, is_active);
create index if not exists restaurant_dining_out_matches_camis_idx
    on public.restaurant_dining_out_matches (
        restaurant_snapshot_id,
        camis,
        review_status
    );
create index if not exists mart_nta_restaurant_kpi_density_idx
    on public.mart_nta_restaurant_kpi (
        enrichment_id,
        restaurants_per_1000_population
    );

alter table public.ref_nta2020 enable row level security;
alter table public.ref_census_tract_nta2020 enable row level security;
alter table public.fact_acs_tract enable row level security;
alter table public.bridge_restaurant_nta2020 enable row level security;
alter table public.dining_out_locations enable row level security;
alter table public.restaurant_dining_out_matches enable row level security;
alter table public.mart_nta_restaurant_kpi enable row level security;
alter table public.loaded_enrichments enable row level security;

revoke all on table public.ref_nta2020 from anon, authenticated;
revoke all on table public.ref_census_tract_nta2020 from anon, authenticated;
revoke all on table public.fact_acs_tract from anon, authenticated;
revoke all on table public.bridge_restaurant_nta2020 from anon, authenticated;
revoke all on table public.dining_out_locations from anon, authenticated;
revoke all on table public.restaurant_dining_out_matches from anon, authenticated;
revoke all on table public.mart_nta_restaurant_kpi from anon, authenticated;
revoke all on table public.loaded_enrichments from anon, authenticated;

comment on table public.ref_nta2020 is
    'Versioned NYC 2020 Neighborhood Tabulation Area reference geometry.';
comment on table public.fact_acs_tract is
    'Selected 2024 ACS 5-year tract estimates and margins of error.';
comment on table public.bridge_restaurant_nta2020 is
    'Auditable point-in-polygon assignment of restaurant snapshots to 2020 NTAs.';
comment on table public.restaurant_dining_out_matches is
    'Auditable Dining Out entity matches; needs_review rows are excluded from KPIs.';
comment on table public.mart_nta_restaurant_kpi is
    'NTA restaurant KPIs; demographics remain null until an ACS-complete run.';

