-- Inspection Risk Analyzer: NYC 311 food complaints + neighborhood (NTA) triage lists.
--
-- 1. Versioned 311 complaint runs: complaints of type "Food Establishment" and
--    "Food Poisoning" (dataset erm2-nwe9) and their auditable restaurant matches
--    (address + ZIP, or a tax lot that holds exactly one restaurant). Loaded by
--    src/publish_complaints_311.py from src/complaints_311.py output.
-- 2. api_restaurant_311_summary: per-restaurant complaint counts for the latest run,
--    displayed beside the risk score. 311 complaints are unverified resident reports and
--    are NOT part of the v2 score; reports/risk_backtest_311.json records whether they add
--    signal in the as-of back-test.
-- 3. mart_restaurant_risk_current: a refreshed copy of api_restaurant_risk_profile so a
--    whole neighborhood can be ranked without recomputing every lateral subquery per
--    request. Refresh with `select public.refresh_restaurant_risk_current();` after each
--    core/enrichment load (a plain table, so later view migrations are not blocked).
-- 4. api_nta_risk_triage (ranked restaurants per NTA) and api_nta_risk_summary (one row per
--    NTA, ranked by the expected share of C-range next routine inspections).
-- All objects are backend-only: RLS on tables, client roles receive no grants.

set lock_timeout = '5s';
set statement_timeout = '60s';

create table if not exists public.loaded_complaint_runs (
    complaint_run_id text primary key,
    raw_run_id text not null,
    restaurant_snapshot_id text not null,
    methodology_version text not null,
    window_start date not null,
    window_end_exclusive date not null,
    complaint_rows bigint not null,
    match_rows bigint not null,
    match_report jsonb not null,
    raw_sha256 text not null,
    loaded_at_utc timestamptz not null default now(),
    constraint loaded_complaint_runs_snapshot_fkey
        foreign key (restaurant_snapshot_id)
        references public.loaded_snapshots (snapshot_id),
    constraint loaded_complaint_runs_window check (window_start < window_end_exclusive),
    constraint loaded_complaint_runs_counts check (complaint_rows >= 0 and match_rows >= 0),
    constraint loaded_complaint_runs_hash check (length(raw_sha256) = 64)
);

create table if not exists public.complaints_311 (
    complaint_run_id text not null
        references public.loaded_complaint_runs (complaint_run_id) on delete cascade,
    unique_key text not null,
    created_date timestamp not null,
    created_day date not null,
    closed_date timestamp,
    complaint_type text not null,
    descriptor text,
    category text not null,
    location_type text,
    incident_address text,
    incident_zip text,
    bbl text,
    latitude double precision,
    longitude double precision,
    status text,
    resolution_description text,
    primary key (complaint_run_id, unique_key),
    constraint complaints_311_type check (
        complaint_type in ('Food Establishment', 'Food Poisoning')
    ),
    constraint complaints_311_category check (category in ('hygiene', 'illness', 'other'))
);

create table if not exists public.restaurant_311_matches (
    complaint_run_id text not null,
    unique_key text not null,
    camis text not null,
    match_method text not null,
    candidate_count integer not null,
    primary key (complaint_run_id, unique_key, camis),
    foreign key (complaint_run_id, unique_key)
        references public.complaints_311 (complaint_run_id, unique_key) on delete cascade,
    constraint restaurant_311_matches_method check (match_method in ('address', 'bbl_unique')),
    constraint restaurant_311_matches_candidates check (candidate_count >= 1)
);

create index if not exists restaurant_311_matches_camis_idx
    on public.restaurant_311_matches (complaint_run_id, camis);

create table if not exists public.mart_restaurant_risk_current (
    snapshot_id text not null,
    enrichment_id text,
    camis text not null,
    dba text,
    boro text,
    address text,
    zipcode text,
    cuisine_description text,
    nta_code text,
    nta_name text,
    risk_score integer,
    risk_band text not null,
    evidence_confidence text not null,
    available_weight integer,
    routine_average_points numeric,
    latest_scored_points numeric,
    non_a_share_points numeric,
    recent_repeat_points numeric,
    recent_routine_mean_score numeric,
    recent_routine_count bigint,
    latest_scored_score integer,
    latest_scored_grade text,
    latest_scored_inspection_date date,
    recent_repeated_code_count bigint,
    methodology_version text not null,
    refreshed_at_utc timestamptz not null default now(),
    primary key (snapshot_id, camis)
);

create index if not exists mart_restaurant_risk_current_nta_idx
    on public.mart_restaurant_risk_current (nta_code, risk_score desc);

alter table public.loaded_complaint_runs enable row level security;
alter table public.complaints_311 enable row level security;
alter table public.restaurant_311_matches enable row level security;
alter table public.mart_restaurant_risk_current enable row level security;

revoke all on table public.loaded_complaint_runs from public, anon, authenticated;
revoke all on table public.complaints_311 from public, anon, authenticated;
revoke all on table public.restaurant_311_matches from public, anon, authenticated;
revoke all on table public.mart_restaurant_risk_current from public, anon, authenticated;

create or replace function public.refresh_restaurant_risk_current()
returns bigint
language plpgsql
set search_path = public
as $$
declare
    refreshed bigint;
begin
    delete from public.mart_restaurant_risk_current;
    insert into public.mart_restaurant_risk_current (
        snapshot_id, enrichment_id, camis, dba, boro, address, zipcode, cuisine_description,
        nta_code, nta_name, risk_score, risk_band, evidence_confidence, available_weight,
        routine_average_points, latest_scored_points, non_a_share_points, recent_repeat_points,
        recent_routine_mean_score, recent_routine_count, latest_scored_score,
        latest_scored_grade, latest_scored_inspection_date, recent_repeated_code_count,
        methodology_version
    )
    select
        snapshot_id, enrichment_id, camis, dba, boro, address, zipcode, cuisine_description,
        nta_code, nta_name, risk_score, risk_band, evidence_confidence, available_weight,
        routine_average_points, latest_scored_points, non_a_share_points, recent_repeat_points,
        recent_routine_mean_score, recent_routine_count, latest_scored_score,
        latest_scored_grade, latest_scored_inspection_date, recent_repeated_code_count,
        methodology_version
    from public.api_restaurant_risk_profile;
    get diagnostics refreshed = row_count;
    return refreshed;
end;
$$;

revoke all on function public.refresh_restaurant_risk_current() from public, anon, authenticated;
grant execute on function public.refresh_restaurant_risk_current() to service_role;

create or replace view public.api_restaurant_311_summary
with (security_invoker = true)
as
with latest_core as (
    select snapshot_id
    from public.loaded_snapshots
    order by loaded_at_utc desc, snapshot_id desc
    limit 1
),
latest_run as (
    select runs.*
    from public.loaded_complaint_runs runs
    join latest_core core on core.snapshot_id = runs.restaurant_snapshot_id
    order by runs.loaded_at_utc desc, runs.complaint_run_id desc
    limit 1
),
first_seen as (
    select i.camis, min(i.inspection_date) as first_inspection_date
    from public.inspections i
    join latest_core core using (snapshot_id)
    group by i.camis
),
attributed as (
    select
        m.camis,
        m.match_method,
        m.candidate_count,
        c.unique_key,
        c.created_day,
        c.complaint_type,
        c.descriptor,
        c.category,
        c.status,
        run.complaint_run_id,
        run.window_end_exclusive as complaints_as_of
    from latest_run run
    join public.restaurant_311_matches m using (complaint_run_id)
    join public.complaints_311 c using (complaint_run_id, unique_key)
    left join first_seen f on f.camis = m.camis
    -- An address can change hands: ignore complaints filed before this operator's
    -- first inspection on record.
    where f.first_inspection_date is null or c.created_day >= f.first_inspection_date
)
select
    camis,
    max(complaint_run_id) as complaint_run_id,
    max(complaints_as_of) as complaints_as_of,
    count(*) filter (where created_day >= complaints_as_of - 90) as complaints_90d,
    count(*) filter (where created_day >= complaints_as_of - 365) as complaints_365d,
    count(*) filter (
        where created_day >= complaints_as_of - 365 and category = 'hygiene'
    ) as hygiene_365d,
    count(*) filter (
        where created_day >= complaints_as_of - 365 and category = 'illness'
    ) as illness_365d,
    count(*) filter (
        where created_day >= complaints_as_of - 365 and category = 'other'
    ) as other_365d,
    count(*) as complaints_total,
    max(created_day) as last_complaint_date,
    bool_or(candidate_count > 1) as shared_address,
    (
        select jsonb_agg(item order by item ->> 'date' desc)
        from (
            select jsonb_build_object(
                'date', inner_rows.created_day,
                'type', inner_rows.complaint_type,
                'descriptor', inner_rows.descriptor,
                'category', inner_rows.category,
                'status', inner_rows.status,
                'sharedAddress', inner_rows.candidate_count > 1
            ) as item
            from attributed inner_rows
            where inner_rows.camis = attributed.camis
            order by inner_rows.created_day desc, inner_rows.unique_key desc
            limit 5
        ) recent
    ) as recent_complaints,
    false as is_verified_violation
from attributed
group by camis;

revoke all on table public.api_restaurant_311_summary from public, anon, authenticated;
grant select on table public.api_restaurant_311_summary to service_role;

comment on view public.api_restaurant_311_summary is
    'NYC 311 Food Establishment / Food Poisoning complaints matched to each restaurant (latest run). Unverified reports shown as context; not part of the risk score.';

create or replace view public.api_nta_risk_triage
with (security_invoker = true)
as
select
    risk.nta_code,
    risk.nta_name,
    row_number() over (
        partition by risk.nta_code
        order by
            risk.risk_score desc,
            case risk.evidence_confidence when 'high' then 0 when 'moderate' then 1 else 2 end,
            risk.recent_routine_mean_score desc nulls last,
            risk.camis
    ) as nta_rank,
    count(*) over (partition by risk.nta_code) as nta_rated_restaurants,
    risk.camis,
    risk.dba,
    risk.boro,
    risk.address,
    risk.zipcode,
    risk.cuisine_description,
    risk.risk_score,
    risk.risk_band,
    risk.evidence_confidence,
    risk.routine_average_points,
    risk.latest_scored_points,
    risk.non_a_share_points,
    risk.recent_repeat_points,
    risk.recent_routine_mean_score,
    risk.latest_scored_score,
    risk.latest_scored_grade,
    risk.latest_scored_inspection_date,
    risk.recent_repeated_code_count,
    coalesce(complaints.complaints_90d, 0) as complaints_90d,
    coalesce(complaints.complaints_365d, 0) as complaints_365d,
    coalesce(complaints.hygiene_365d, 0) as hygiene_365d,
    coalesce(complaints.illness_365d, 0) as illness_365d,
    complaints.last_complaint_date,
    coalesce(complaints.shared_address, false) as complaints_shared_address,
    complaints.complaints_as_of,
    risk.snapshot_id,
    risk.enrichment_id,
    risk.methodology_version,
    risk.refreshed_at_utc
from public.mart_restaurant_risk_current risk
left join public.api_restaurant_311_summary complaints using (camis)
where risk.nta_code is not null
  and risk.risk_band in ('low', 'watch', 'elevated', 'high');

revoke all on table public.api_nta_risk_triage from public, anon, authenticated;
grant select on table public.api_nta_risk_triage to service_role;

comment on view public.api_nta_risk_triage is
    'Restaurants with a displayable v2 risk band ranked inside their 2020 NTA (score, then evidence, then routine average), with 311 complaint context.';

create or replace view public.api_nta_risk_summary
with (security_invoker = true)
as
with band_rates (risk_band, next_routine_c_range_rate) as (
    -- reports/risk_backtest_v2.json (v2_band_outcomes), snapshot 20261104T160158Z.
    values
        ('low', 0.0633::numeric),
        ('watch', 0.1261::numeric),
        ('elevated', 0.2412::numeric),
        ('high', 0.3531::numeric)
),
per_nta as (
    select
        triage.nta_code,
        max(triage.nta_name) as nta_name,
        count(*) as rated_restaurants,
        count(*) filter (where triage.risk_band = 'high') as high,
        count(*) filter (where triage.risk_band = 'elevated') as elevated,
        count(*) filter (where triage.risk_band = 'watch') as watch,
        count(*) filter (where triage.risk_band = 'low') as low,
        round(
            avg((triage.risk_band in ('high', 'elevated'))::int)::numeric, 4
        ) as high_or_elevated_share,
        percentile_cont(0.5) within group (order by triage.risk_score) as median_risk_score,
        round(avg(rates.next_routine_c_range_rate), 4) as expected_c_range_rate,
        round(sum(rates.next_routine_c_range_rate), 1) as expected_c_range_restaurants,
        round(
            sum(rates.next_routine_c_range_rate) filter (where triage.nta_rank <= 25), 1
        ) as expected_c_range_in_top_25,
        count(*) filter (where triage.complaints_365d > 0) as restaurants_with_311_365d,
        sum(triage.complaints_365d) as complaints_311_365d,
        sum(triage.illness_365d) as illness_311_365d
    from public.api_nta_risk_triage triage
    join band_rates rates using (risk_band)
    group by triage.nta_code
),
mapped as (
    select nta_code, count(*) as restaurants
    from public.mart_restaurant_risk_current
    where nta_code is not null
    group by nta_code
)
select
    per_nta.*,
    mapped.restaurants,
    round(100.0 * per_nta.complaints_311_365d / nullif(mapped.restaurants, 0), 2)
        as complaints_311_per_100_restaurants,
    case
        when per_nta.rated_restaurants >= 20 then rank() over (
            order by
                case when per_nta.rated_restaurants >= 20 then per_nta.expected_c_range_rate end
                desc nulls last
        )
    end as nta_risk_rank,
    'risk_rules_v2_2026_11'::text as methodology_version
from per_nta
join mapped using (nta_code);

revoke all on table public.api_nta_risk_summary from public, anon, authenticated;
grant select on table public.api_nta_risk_summary to service_role;

comment on view public.api_nta_risk_summary is
    'One row per 2020 NTA: v2 band mix, expected C-range share from back-test band outcomes, and 311 complaint density. NTAs with fewer than 20 rated restaurants are not ranked.';
