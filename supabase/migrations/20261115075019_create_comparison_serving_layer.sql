-- Remote migration version: 20261115075019.
-- Sprint 0 serving contract for the Restaurant Comparison Tool.
--
-- The normalized and enrichment tables remain private. These security-invoker
-- views are only callable by service_role; the public browser reaches them
-- through the input-validating restaurant-comparison Edge Function.

create index if not exists restaurants_snapshot_dba_search_idx
    on public.restaurants (snapshot_id, lower(dba) text_pattern_ops, camis);

create index if not exists inspections_restaurant_history_idx
    on public.inspections (snapshot_id, camis, inspection_date desc, inspection_id desc)
    include (score, grade, inspection_type, action, inspection_status, record_date);

create index if not exists violations_inspection_cover_idx
    on public.violations (snapshot_id, inspection_id, violation_code)
    include (critical_flag, violation_description);

create or replace view public.api_data_version
with (security_invoker = true)
as
with latest_core as (
    select
        snapshot_id,
        loaded_at_utc
    from public.loaded_snapshots
    order by loaded_at_utc desc, snapshot_id desc
    limit 1
),
latest_enrichment as (
    select
        enrichment_id,
        restaurant_snapshot_id,
        acs_vintage,
        loaded_at_utc
    from public.loaded_enrichments
    where status = 'full_analytics_ready'
    order by loaded_at_utc desc, enrichment_id desc
    limit 1
)
select
    core.snapshot_id,
    enrichment.enrichment_id,
    enrichment.acs_vintage,
    (
        select max(r.record_date)
        from public.restaurants r
        where r.snapshot_id = core.snapshot_id
    ) as data_as_of_date,
    core.loaded_at_utc as core_loaded_at_utc,
    enrichment.loaded_at_utc as enrichment_loaded_at_utc
from latest_core core
left join latest_enrichment enrichment
    on enrichment.restaurant_snapshot_id = core.snapshot_id;

create or replace view public.api_restaurant_search
with (security_invoker = true)
as
with latest_core as (
    select snapshot_id
    from public.loaded_snapshots
    order by loaded_at_utc desc, snapshot_id desc
    limit 1
),
latest_enrichment as (
    select enrichment_id, restaurant_snapshot_id
    from public.loaded_enrichments
    where status = 'full_analytics_ready'
    order by loaded_at_utc desc, enrichment_id desc
    limit 1
),
latest_inspection as (
    select distinct on (i.camis)
        i.camis,
        i.inspection_date,
        i.score,
        i.grade
    from public.inspections i
    join latest_core core using (snapshot_id)
    order by i.camis, i.inspection_date desc, i.inspection_id desc
)
select
    r.camis,
    r.dba,
    lower(coalesce(r.dba, '')) as dba_search,
    r.boro,
    concat_ws(' ', r.building, r.street) as address,
    r.zipcode,
    r.cuisine_description,
    inspection.inspection_date as latest_inspection_date,
    inspection.score as latest_score,
    inspection.grade as latest_grade,
    bridge.nta_code,
    kpi.nta_name
from public.restaurants r
join latest_core core using (snapshot_id)
left join latest_inspection inspection using (camis)
left join latest_enrichment enrichment
    on enrichment.restaurant_snapshot_id = r.snapshot_id
left join public.bridge_restaurant_nta2020 bridge
    on bridge.restaurant_snapshot_id = r.snapshot_id
   and bridge.enrichment_id = enrichment.enrichment_id
   and bridge.camis = r.camis
   and bridge.match_status = 'matched'
left join public.mart_nta_restaurant_kpi kpi
    on kpi.restaurant_snapshot_id = r.snapshot_id
   and kpi.enrichment_id = enrichment.enrichment_id
   and kpi.nta_code = bridge.nta_code;

create or replace view public.api_restaurant_comparison
with (security_invoker = true)
as
with latest_core as (
    select snapshot_id
    from public.loaded_snapshots
    order by loaded_at_utc desc, snapshot_id desc
    limit 1
),
latest_enrichment as (
    select enrichment_id, restaurant_snapshot_id, acs_vintage
    from public.loaded_enrichments
    where status = 'full_analytics_ready'
    order by loaded_at_utc desc, enrichment_id desc
    limit 1
),
data_version as (
    select * from public.api_data_version
),
violation_by_inspection as (
    select
        v.snapshot_id,
        v.inspection_id,
        count(*) as violation_count,
        count(*) filter (
            where lower(coalesce(v.critical_flag, '')) = 'critical'
        ) as critical_violation_count
    from public.violations v
    join latest_core core using (snapshot_id)
    group by v.snapshot_id, v.inspection_id
),
inspection_events as (
    select
        i.*,
        coalesce(v.violation_count, 0) as violation_count,
        coalesce(v.critical_violation_count, 0) as critical_violation_count
    from public.inspections i
    join latest_core core using (snapshot_id)
    left join violation_by_inspection v using (snapshot_id, inspection_id)
),
latest_inspection as (
    select distinct on (i.camis)
        i.camis,
        i.inspection_date,
        i.inspection_type,
        i.action,
        i.score,
        i.grade,
        i.inspection_status,
        i.violation_count,
        i.critical_violation_count
    from inspection_events i
    order by i.camis, i.inspection_date desc, i.inspection_id desc
),
inspection_rollup as (
    select
        i.camis,
        count(*) as inspection_count,
        count(i.score) as scored_inspection_count,
        count(*) filter (where i.critical_violation_count > 0) as critical_inspection_count,
        count(*) filter (where i.grade in ('A', 'B', 'C')) as graded_inspection_count,
        count(*) filter (where i.grade = 'A') as grade_a_inspection_count,
        count(*) filter (where i.grade in ('B', 'C')) as non_a_inspection_count,
        round(
            count(*) filter (where i.critical_violation_count > 0)::numeric
            / nullif(count(*), 0),
            4
        ) as critical_inspection_rate,
        round(
            count(*) filter (where i.grade = 'A')::numeric
            / nullif(count(*) filter (where i.grade in ('A', 'B', 'C')), 0),
            4
        ) as grade_a_share,
        round(
            count(*) filter (where i.grade in ('B', 'C'))::numeric
            / nullif(count(*) filter (where i.grade in ('A', 'B', 'C')), 0),
            4
        ) as historical_non_a_rate
    from inspection_events i
    group by i.camis
),
repeated_codes as (
    select
        i.camis,
        v.violation_code
    from public.inspections i
    join latest_core core using (snapshot_id)
    join public.violations v using (snapshot_id, inspection_id)
    group by i.camis, v.violation_code
    having count(distinct i.inspection_id) >= 2
),
repeat_rollup as (
    select camis, count(*) as repeated_violation_code_count
    from repeated_codes
    group by camis
),
outdoor_rollup as (
    select
        matches.camis,
        bool_or(matches.review_status = 'auto_accepted') as has_confirmed_match,
        bool_or(matches.review_status = 'needs_review') as has_review_match,
        max(matches.match_score) filter (
            where matches.review_status = 'auto_accepted'
        ) as accepted_match_score,
        min(matches.distance_meters) filter (
            where matches.review_status = 'auto_accepted'
        ) as accepted_distance_meters
    from public.restaurant_dining_out_matches matches
    join latest_enrichment enrichment
      on enrichment.restaurant_snapshot_id = matches.restaurant_snapshot_id
     and enrichment.enrichment_id = matches.enrichment_id
    group by matches.camis
),
peer_groups as (
    select
        bridge.nta_code,
        r.cuisine_description,
        count(*) as peer_group_size
    from public.bridge_restaurant_nta2020 bridge
    join latest_enrichment enrichment
      on enrichment.restaurant_snapshot_id = bridge.restaurant_snapshot_id
     and enrichment.enrichment_id = bridge.enrichment_id
    join public.restaurants r
      on r.snapshot_id = bridge.restaurant_snapshot_id
     and r.camis = bridge.camis
    where bridge.match_status = 'matched'
    group by bridge.nta_code, r.cuisine_description
)
select
    r.snapshot_id,
    enrichment.enrichment_id,
    data_version.acs_vintage,
    data_version.data_as_of_date,
    r.camis,
    r.dba,
    r.boro,
    concat_ws(' ', r.building, r.street) as address,
    r.zipcode,
    r.cuisine_description,
    r.latitude,
    r.longitude,
    r.not_yet_inspected,
    r.has_data_quality_warning,
    latest.inspection_date as latest_inspection_date,
    latest.inspection_type as latest_inspection_type,
    latest.action as latest_action,
    latest.score as latest_score,
    latest.grade as latest_grade,
    latest.inspection_status as latest_inspection_status,
    latest.violation_count as latest_violation_count,
    latest.critical_violation_count as latest_critical_violation_count,
    case
        when latest.inspection_date is null then null
        else data_version.data_as_of_date - latest.inspection_date
    end as days_since_last_inspection,
    coalesce(rollup.inspection_count, 0) as inspection_count,
    coalesce(rollup.scored_inspection_count, 0) as scored_inspection_count,
    coalesce(rollup.critical_inspection_count, 0) as critical_inspection_count,
    rollup.critical_inspection_rate,
    rollup.graded_inspection_count,
    rollup.grade_a_inspection_count,
    rollup.non_a_inspection_count,
    rollup.grade_a_share,
    rollup.historical_non_a_rate,
    coalesce(repeats.repeated_violation_code_count, 0) as repeated_violation_code_count,
    case
        when outdoor.has_confirmed_match then 'confirmed'
        when outdoor.has_review_match then 'needs_review'
        else 'no_match'
    end as outdoor_dining_status,
    outdoor.accepted_match_score as outdoor_match_score,
    outdoor.accepted_distance_meters as outdoor_distance_meters,
    bridge.nta_code,
    bridge.match_status as nta_match_status,
    kpi.nta_name,
    kpi.nta_type,
    kpi.population,
    kpi.population_moe,
    kpi.restaurant_count as nta_restaurant_count,
    kpi.restaurants_per_1000_population,
    kpi.inspection_count as nta_inspection_count,
    kpi.critical_inspection_rate as nta_critical_inspection_rate,
    kpi.grade_a_share_latest as nta_grade_a_share_latest,
    kpi.cuisine_hhi,
    kpi.outdoor_restaurant_count as nta_outdoor_restaurant_count,
    kpi.outdoor_dining_penetration,
    kpi.poverty_rate,
    kpi.renter_share,
    kpi.unemployment_rate,
    kpi.public_transit_share,
    kpi.walk_share,
    kpi.bachelors_or_higher_share,
    peers.peer_group_size
from public.restaurants r
join latest_core core using (snapshot_id)
cross join data_version
left join latest_enrichment enrichment
    on enrichment.restaurant_snapshot_id = r.snapshot_id
left join latest_inspection latest using (camis)
left join inspection_rollup rollup using (camis)
left join repeat_rollup repeats using (camis)
left join outdoor_rollup outdoor using (camis)
left join public.bridge_restaurant_nta2020 bridge
    on bridge.restaurant_snapshot_id = r.snapshot_id
   and bridge.enrichment_id = enrichment.enrichment_id
   and bridge.camis = r.camis
left join public.mart_nta_restaurant_kpi kpi
    on kpi.restaurant_snapshot_id = r.snapshot_id
   and kpi.enrichment_id = enrichment.enrichment_id
   and kpi.nta_code = bridge.nta_code
left join peer_groups peers
    on peers.nta_code = bridge.nta_code
   and peers.cuisine_description = r.cuisine_description;

create or replace view public.api_restaurant_inspection_history
with (security_invoker = true)
as
with latest_core as (
    select snapshot_id
    from public.loaded_snapshots
    order by loaded_at_utc desc, snapshot_id desc
    limit 1
),
violation_by_inspection as (
    select
        v.snapshot_id,
        v.inspection_id,
        count(*) as violation_count,
        count(*) filter (
            where lower(coalesce(v.critical_flag, '')) = 'critical'
        ) as critical_violation_count
    from public.violations v
    join latest_core core using (snapshot_id)
    group by v.snapshot_id, v.inspection_id
),
with_previous as (
    select
        i.snapshot_id,
        i.camis,
        i.inspection_id,
        i.inspection_date,
        i.inspection_type,
        i.action,
        i.score,
        i.grade,
        i.inspection_status,
        i.has_data_quality_warning,
        coalesce(v.violation_count, 0) as violation_count,
        coalesce(v.critical_violation_count, 0) as critical_violation_count,
        lag(i.score) over (
            partition by i.camis
            order by i.inspection_date, i.inspection_id
        ) as previous_score
    from public.inspections i
    join latest_core core using (snapshot_id)
    left join violation_by_inspection v using (snapshot_id, inspection_id)
),
ranked as (
    select
        history.*,
        row_number() over (
            partition by history.camis
            order by history.inspection_date desc, history.inspection_id desc
        ) as recency_rank
    from with_previous history
)
select
    snapshot_id,
    camis,
    inspection_id,
    inspection_date,
    inspection_type,
    action,
    score,
    previous_score,
    case
        when score is null or previous_score is null then null
        else score - previous_score
    end as score_change_from_previous,
    grade,
    inspection_status,
    violation_count,
    critical_violation_count,
    critical_violation_count > 0 as has_critical_violation,
    has_data_quality_warning,
    recency_rank
from ranked
where recency_rank <= 5;

create or replace view public.api_restaurant_violation_patterns
with (security_invoker = true)
as
with latest_core as (
    select snapshot_id
    from public.loaded_snapshots
    order by loaded_at_utc desc, snapshot_id desc
    limit 1
)
select
    i.snapshot_id,
    i.camis,
    v.violation_code,
    max(v.violation_description) as violation_description,
    count(distinct i.inspection_id) as inspection_occurrences,
    count(distinct i.inspection_id) filter (
        where lower(coalesce(v.critical_flag, '')) = 'critical'
    ) as critical_inspection_occurrences,
    max(i.inspection_date) as last_seen_date
from public.inspections i
join latest_core core using (snapshot_id)
join public.violations v using (snapshot_id, inspection_id)
group by i.snapshot_id, i.camis, v.violation_code
having count(distinct i.inspection_id) >= 2;

revoke all on table public.api_data_version from public, anon, authenticated;
revoke all on table public.api_restaurant_search from public, anon, authenticated;
revoke all on table public.api_restaurant_comparison from public, anon, authenticated;
revoke all on table public.api_restaurant_inspection_history from public, anon, authenticated;
revoke all on table public.api_restaurant_violation_patterns from public, anon, authenticated;

grant select on table public.api_data_version to service_role;
grant select on table public.api_restaurant_search to service_role;
grant select on table public.api_restaurant_comparison to service_role;
grant select on table public.api_restaurant_inspection_history to service_role;
grant select on table public.api_restaurant_violation_patterns to service_role;

comment on view public.api_data_version is
    'Current complete core/enrichment versions and the source record date.';
comment on view public.api_restaurant_search is
    'Narrow restaurant picker contract for the comparison UI.';
comment on view public.api_restaurant_comparison is
    'One-row-per-restaurant comparison metrics; tract median income is intentionally omitted.';
comment on view public.api_restaurant_inspection_history is
    'Most recent five inspection events per restaurant, with inspection-grain critical metrics.';
comment on view public.api_restaurant_violation_patterns is
    'Violation codes repeated across at least two distinct inspection events.';
