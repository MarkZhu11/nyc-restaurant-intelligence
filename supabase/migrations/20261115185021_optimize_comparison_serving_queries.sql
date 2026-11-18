-- Remote migration version: 20261115185021.
-- Push comparison work down to the selected CAMIS values. The first serving
-- view version aggregated the complete inspection/violation snapshot before an
-- outer filter could be applied; these lateral aggregates use the restaurant
-- history indexes and only touch the two to four selected restaurants.

create index if not exists restaurants_snapshot_record_date_idx
    on public.restaurants (snapshot_id, record_date desc);

drop view public.api_restaurant_search;

create view public.api_restaurant_search
with (security_invoker = true)
as
with latest_core as (
    select snapshot_id
    from public.loaded_snapshots
    order by loaded_at_utc desc, snapshot_id desc
    limit 1
)
select
    r.camis,
    r.dba,
    lower(r.dba) as dba_search,
    r.boro,
    concat_ws(' ', r.building, r.street) as address,
    r.zipcode,
    r.cuisine_description
from public.restaurants r
join latest_core core using (snapshot_id);

revoke all on table public.api_restaurant_search from public, anon, authenticated;
grant select on table public.api_restaurant_search to service_role;

comment on view public.api_restaurant_search is
    'Minimal indexed restaurant picker contract; comparison details load after selection.';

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
    case
        when bridge.nta_code is null or r.cuisine_description is null then null
        else peers.peer_group_size
    end as peer_group_size
from public.restaurants r
join latest_core core using (snapshot_id)
cross join data_version
left join latest_enrichment enrichment
    on enrichment.restaurant_snapshot_id = r.snapshot_id
left join lateral (
    select
        i.inspection_date,
        i.inspection_type,
        i.action,
        i.score,
        i.grade,
        i.inspection_status,
        (
            select count(*)
            from public.violations v
            where v.snapshot_id = i.snapshot_id
              and v.inspection_id = i.inspection_id
        ) as violation_count,
        (
            select count(*)
            from public.violations v
            where v.snapshot_id = i.snapshot_id
              and v.inspection_id = i.inspection_id
              and lower(coalesce(v.critical_flag, '')) = 'critical'
        ) as critical_violation_count
    from public.inspections i
    where i.snapshot_id = r.snapshot_id
      and i.camis = r.camis
    order by i.inspection_date desc, i.inspection_id desc
    limit 1
) latest on true
left join lateral (
    select
        count(*) as inspection_count,
        count(i.score) as scored_inspection_count,
        count(*) filter (
            where exists (
                select 1
                from public.violations v
                where v.snapshot_id = i.snapshot_id
                  and v.inspection_id = i.inspection_id
                  and lower(coalesce(v.critical_flag, '')) = 'critical'
            )
        ) as critical_inspection_count,
        count(*) filter (where i.grade in ('A', 'B', 'C')) as graded_inspection_count,
        count(*) filter (where i.grade = 'A') as grade_a_inspection_count,
        count(*) filter (where i.grade in ('B', 'C')) as non_a_inspection_count,
        round(
            count(*) filter (
                where exists (
                    select 1
                    from public.violations v
                    where v.snapshot_id = i.snapshot_id
                      and v.inspection_id = i.inspection_id
                      and lower(coalesce(v.critical_flag, '')) = 'critical'
                )
            )::numeric / nullif(count(*), 0),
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
    from public.inspections i
    where i.snapshot_id = r.snapshot_id
      and i.camis = r.camis
) rollup on true
left join lateral (
    select count(*) as repeated_violation_code_count
    from (
        select v.violation_code
        from public.inspections i
        join public.violations v using (snapshot_id, inspection_id)
        where i.snapshot_id = r.snapshot_id
          and i.camis = r.camis
        group by v.violation_code
        having count(distinct i.inspection_id) >= 2
    ) repeated
) repeats on true
left join lateral (
    select
        bool_or(matches.review_status = 'auto_accepted') as has_confirmed_match,
        bool_or(matches.review_status = 'needs_review') as has_review_match,
        max(matches.match_score) filter (
            where matches.review_status = 'auto_accepted'
        ) as accepted_match_score,
        min(matches.distance_meters) filter (
            where matches.review_status = 'auto_accepted'
        ) as accepted_distance_meters
    from public.restaurant_dining_out_matches matches
    where matches.restaurant_snapshot_id = r.snapshot_id
      and matches.enrichment_id = enrichment.enrichment_id
      and matches.camis = r.camis
) outdoor on true
left join public.bridge_restaurant_nta2020 bridge
    on bridge.restaurant_snapshot_id = r.snapshot_id
   and bridge.enrichment_id = enrichment.enrichment_id
   and bridge.camis = r.camis
left join public.mart_nta_restaurant_kpi kpi
    on kpi.restaurant_snapshot_id = r.snapshot_id
   and kpi.enrichment_id = enrichment.enrichment_id
   and kpi.nta_code = bridge.nta_code
left join lateral (
    select count(*) as peer_group_size
    from public.bridge_restaurant_nta2020 peer_bridge
    join public.restaurants peer_restaurant
      on peer_restaurant.snapshot_id = peer_bridge.restaurant_snapshot_id
     and peer_restaurant.camis = peer_bridge.camis
    where peer_bridge.restaurant_snapshot_id = r.snapshot_id
      and peer_bridge.enrichment_id = enrichment.enrichment_id
      and peer_bridge.nta_code = bridge.nta_code
      and peer_bridge.match_status = 'matched'
      and peer_restaurant.cuisine_description = r.cuisine_description
) peers on true;

revoke all on table public.api_restaurant_comparison from public, anon, authenticated;
grant select on table public.api_restaurant_comparison to service_role;
