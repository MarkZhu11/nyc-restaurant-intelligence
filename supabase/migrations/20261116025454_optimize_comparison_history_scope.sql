-- Scope inspection-history work to the restaurants selected by the caller.
--
-- The previous view pre-aggregated violations for the entire current snapshot
-- before PostgREST could apply the CAMIS filter. On a cold database cache that
-- made a two-restaurant comparison wait several seconds. This definition starts
-- from restaurants, uses the existing per-restaurant history index, and reads
-- only the six events needed to return five rows with a correct previous score.

create or replace view public.api_restaurant_inspection_history
with (security_invoker = true)
as
with latest_core as (
    select snapshot_id
    from public.loaded_snapshots
    order by loaded_at_utc desc, snapshot_id desc
    limit 1
),
recent as (
    select
        restaurant.snapshot_id,
        restaurant.camis,
        inspection.inspection_id,
        inspection.inspection_date,
        inspection.inspection_type,
        inspection.action,
        inspection.score,
        inspection.grade,
        inspection.inspection_status,
        inspection.has_data_quality_warning,
        coalesce(violation_counts.violation_count, 0) as violation_count,
        coalesce(violation_counts.critical_violation_count, 0) as critical_violation_count,
        row_number() over (
            partition by restaurant.camis
            order by inspection.inspection_date desc, inspection.inspection_id desc
        ) as recency_rank
    from public.restaurants restaurant
    join latest_core core using (snapshot_id)
    cross join lateral (
        select candidate.*
        from public.inspections candidate
        where candidate.snapshot_id = restaurant.snapshot_id
          and candidate.camis = restaurant.camis
        order by candidate.inspection_date desc, candidate.inspection_id desc
        limit 6
    ) inspection
    left join lateral (
        select
            count(*) as violation_count,
            count(*) filter (
                where lower(coalesce(violation.critical_flag, '')) = 'critical'
            ) as critical_violation_count
        from public.violations violation
        where violation.snapshot_id = inspection.snapshot_id
          and violation.inspection_id = inspection.inspection_id
    ) violation_counts on true
),
with_previous as (
    select
        recent.*,
        lead(score) over (
            partition by camis
            order by inspection_date desc, inspection_id desc
        ) as previous_score
    from recent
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
from with_previous
where recency_rank <= 5;

revoke all on table public.api_restaurant_inspection_history
from public, anon, authenticated;

grant select on table public.api_restaurant_inspection_history to service_role;

comment on view public.api_restaurant_inspection_history is
    'Five most recent inspection events per selected restaurant, scoped through indexed lateral lookups.';
