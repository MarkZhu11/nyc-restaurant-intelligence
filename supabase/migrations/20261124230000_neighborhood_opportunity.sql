-- Neighborhood Opportunity v1: location ranking and cuisine supply gaps per NTA.
--
-- One published run = one validated artifact built by src/neighborhood_opportunity.py from
-- one restaurant snapshot and one enrichment bundle. The run row keeps the whole artifact
-- (the portal reads it in one request and re-weights in the browser); the two mart tables
-- hold the same numbers in relational form for SQL analysis and audits.
--
-- Supply-side only: a "gap" means fewer restaurants than demographically similar NTAs,
-- not proven demand. See docs/neighborhood_opportunity.md.
set lock_timeout = '5s';
set statement_timeout = '60s';

create schema if not exists private_neighborhood_opportunity;

create table if not exists private_neighborhood_opportunity.runs (
    run_id text primary key,
    artifact_version integer not null,
    restaurant_snapshot_id text not null,
    enrichment_id text not null,
    acs_vintage integer,
    generated_at_utc timestamptz not null,
    nta_eligible integer not null,
    nta_excluded integer not null,
    cuisine_count integer not null,
    gap_cell_count integer not null,
    config jsonb not null,
    backtest jsonb not null,
    artifact jsonb not null,
    published_at timestamptz,
    constraint runs_run_id_format check (run_id ~ '^[0-9a-f]{64}$'),
    constraint runs_counts check (
        nta_eligible > 0 and nta_excluded >= 0 and cuisine_count > 0 and gap_cell_count >= 0
    )
);

create table if not exists private_neighborhood_opportunity.nta_scores (
    run_id text not null references private_neighborhood_opportunity.runs (run_id)
        on delete cascade,
    nta_code text not null,
    nta_name text not null,
    borough text,
    population integer not null,
    restaurant_count integer not null,
    restaurants_per_1000 double precision,
    median_income_approx double precision,
    walk_transit_share double precision,
    population_density double precision,
    recent_openings_per_1000 double precision,
    percentiles jsonb not null,
    default_score double precision not null,
    default_rank integer not null,
    gap_count integer not null,
    peers jsonb not null,
    top_gaps jsonb not null,
    primary key (run_id, nta_code),
    constraint nta_scores_score check (default_score between 0 and 100),
    constraint nta_scores_rank check (default_rank >= 1),
    unique (run_id, default_rank)
);

create table if not exists private_neighborhood_opportunity.nta_cuisine_cells (
    run_id text not null references private_neighborhood_opportunity.runs (run_id)
        on delete cascade,
    nta_code text not null,
    cuisine text not null,
    observed integer not null,
    expected double precision not null,
    headroom double precision,
    is_gap boolean not null,
    primary key (run_id, nta_code, cuisine),
    foreign key (run_id, nta_code)
        references private_neighborhood_opportunity.nta_scores (run_id, nta_code)
        on delete cascade,
    constraint nta_cuisine_cells_values check (
        observed >= 0 and expected >= 0 and (headroom is null or headroom between -1 and 1)
    )
);

create index if not exists nta_cuisine_cells_gap_idx
    on private_neighborhood_opportunity.nta_cuisine_cells (run_id, cuisine)
    where is_gap;

alter table private_neighborhood_opportunity.runs enable row level security;
alter table private_neighborhood_opportunity.nta_scores enable row level security;
alter table private_neighborhood_opportunity.nta_cuisine_cells enable row level security;

revoke all on all tables in schema private_neighborhood_opportunity
    from public, anon, authenticated;
grant usage on schema private_neighborhood_opportunity to anon, authenticated;
grant select on table private_neighborhood_opportunity.runs to anon, authenticated;
grant select on table private_neighborhood_opportunity.nta_scores to anon, authenticated;
grant select on table private_neighborhood_opportunity.nta_cuisine_cells
    to anon, authenticated;

drop policy if exists "published opportunity runs are readable"
    on private_neighborhood_opportunity.runs;
create policy "published opportunity runs are readable"
    on private_neighborhood_opportunity.runs
    for select to anon, authenticated
    using (published_at is not null);

drop policy if exists "published opportunity scores are readable"
    on private_neighborhood_opportunity.nta_scores;
create policy "published opportunity scores are readable"
    on private_neighborhood_opportunity.nta_scores
    for select to anon, authenticated
    using (
        exists (
            select 1 from private_neighborhood_opportunity.runs r
            where r.run_id = nta_scores.run_id and r.published_at is not null
        )
    );

drop policy if exists "published opportunity cells are readable"
    on private_neighborhood_opportunity.nta_cuisine_cells;
create policy "published opportunity cells are readable"
    on private_neighborhood_opportunity.nta_cuisine_cells
    for select to anon, authenticated
    using (
        exists (
            select 1 from private_neighborhood_opportunity.runs r
            where r.run_id = nta_cuisine_cells.run_id and r.published_at is not null
        )
    );

-- Latest published run, whole artifact (what the portal reads).
create or replace view public.neighborhood_opportunity_latest_api
with (security_invoker = true)
as
select run_id, restaurant_snapshot_id, enrichment_id, acs_vintage, generated_at_utc,
       published_at, artifact
from private_neighborhood_opportunity.runs
where published_at is not null
order by published_at desc, run_id desc
limit 1;

-- Default ranking of the latest published run, one row per eligible NTA.
create or replace view public.neighborhood_opportunity_ranking_api
with (security_invoker = true)
as
with latest as (
    select run_id from private_neighborhood_opportunity.runs
    where published_at is not null
    order by published_at desc, run_id desc
    limit 1
)
select s.run_id, s.default_rank, s.nta_code, s.nta_name, s.borough, s.population,
       s.restaurant_count, s.restaurants_per_1000, s.median_income_approx,
       s.walk_transit_share, s.recent_openings_per_1000, s.percentiles, s.default_score,
       s.gap_count, s.top_gaps
from private_neighborhood_opportunity.nta_scores s
join latest using (run_id);

-- Flagged cuisine gaps of the latest published run.
create or replace view public.nta_cuisine_gap_api
with (security_invoker = true)
as
with latest as (
    select run_id from private_neighborhood_opportunity.runs
    where published_at is not null
    order by published_at desc, run_id desc
    limit 1
)
select c.run_id, c.nta_code, s.nta_name, s.borough, c.cuisine, c.observed, c.expected,
       round((c.expected - c.observed)::numeric, 2) as shortfall, c.headroom
from private_neighborhood_opportunity.nta_cuisine_cells c
join latest using (run_id)
join private_neighborhood_opportunity.nta_scores s using (run_id, nta_code)
where c.is_gap;

revoke all on table public.neighborhood_opportunity_latest_api
    from public, anon, authenticated;
revoke all on table public.neighborhood_opportunity_ranking_api
    from public, anon, authenticated;
revoke all on table public.nta_cuisine_gap_api from public, anon, authenticated;
grant select on table public.neighborhood_opportunity_latest_api to anon, authenticated;
grant select on table public.neighborhood_opportunity_ranking_api to anon, authenticated;
grant select on table public.nta_cuisine_gap_api to anon, authenticated;

comment on view public.neighborhood_opportunity_latest_api is
    'Latest published Neighborhood Opportunity artifact. Supply-side only; not demand.';
comment on view public.neighborhood_opportunity_ranking_api is
    'Default-weight NTA ranking of the latest run. Weights are re-applied in the client.';
comment on view public.nta_cuisine_gap_api is
    'Cuisines an NTA has fewer of than its demographic peers (latest run).';
