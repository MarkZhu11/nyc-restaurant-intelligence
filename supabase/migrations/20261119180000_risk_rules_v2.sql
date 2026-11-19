-- Risk rules v2: evidence-calibrated inspection triage.
--
-- Why v2 exists (see docs/risk_score_methodology.md for the full back-test):
--   * v1 took "latest score" from the latest inspection of any type. Administrative,
--     Smoke-Free Air Act, Calorie Posting and Trans Fat inspections carry no score, so
--     the largest component silently dropped out for many restaurants.
--   * v1 "score worsened" compared re-inspections with the next cycle's initial
--     inspection. Initial inspections score about 5 points higher than the
--     re-inspection before them, so ~58% of normal cycles looked like deterioration.
--     In an as-of back-test the trend signal had AUC 0.49 (no predictive value).
--   * v1 penalized long gaps since the last inspection. The median gap between routine
--     inspections is ~500 days, so the rule penalized typical restaurants; back-test
--     AUC was 0.47 (slightly inverted).
--   * v1 counted critical-violation events in absolute terms. 86% of scored
--     inspections contain at least one critical violation, so the count mostly
--     measured how many times a restaurant had been inspected.
--
-- v2 keeps four components that each showed signal in the back-test and expresses
-- them on a continuous 0-28 score scale anchored to the DOHMH C-grade threshold:
--   recent routine inspection average 45, latest scored inspection 25,
--   historical non-A grade share 20, codes repeated across the last three scored
--   inspections 10.
-- Back-test (14,717 restaurants, latest routine initial inspection as the outcome,
-- features from earlier inspections only; reports/risk_backtest_v2.json):
--   AUC 0.688 for a C-range score (>=28) and 0.703 for a non-A score (>=14),
--   versus about 0.63 for v1. It is still a triage aid, not a prediction.
-- Inter-Agency Task Force visits (97% score 0) are not treated as scored inspections.
--
-- Peer comparison, days since inspection, and the latest score change are returned
-- as context only; none of them improved the back-test when added to the score.
-- A band is only shown when the evidence is at least "moderate".

set lock_timeout = '5s';
set statement_timeout = '60s';

-- Comparison view: append latest *scored* inspection and recent routine average,
-- and count peers excluding the restaurant itself (matching the risk view).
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
    end as peer_group_size,
    latest_scored.inspection_date as latest_scored_inspection_date,
    latest_scored.inspection_type as latest_scored_inspection_type,
    latest_scored.score as latest_scored_score,
    latest_scored.grade as latest_scored_grade,
    routine.recent_routine_mean_score,
    coalesce(routine.recent_routine_count, 0) as recent_routine_count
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
    select i.inspection_date, i.inspection_type, i.score, i.grade
    from public.inspections i
    where i.snapshot_id = r.snapshot_id
      and i.camis = r.camis
      and i.score is not null
      -- Inter-Agency Task Force visits score ~0 (97% are 0) and are not sanitary grading.
      and i.inspection_type not like 'Inter-Agency Task Force%'
    order by i.inspection_date desc, i.inspection_id desc
    limit 1
) latest_scored on true
left join lateral (
    select
        round(avg(recent.score)::numeric, 2) as recent_routine_mean_score,
        count(*) as recent_routine_count
    from (
        select i.score
        from public.inspections i
        where i.snapshot_id = r.snapshot_id
          and i.camis = r.camis
          and i.score is not null
          and i.inspection_type in (
              'Cycle Inspection / Initial Inspection',
              'Pre-permit (Operational) / Initial Inspection'
          )
        order by i.inspection_date desc, i.inspection_id desc
        limit 3
    ) recent
) routine on true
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
      and peer_restaurant.camis <> r.camis
) peers on true;

revoke all on table public.api_restaurant_comparison from public, anon, authenticated;
grant select on table public.api_restaurant_comparison to service_role;

comment on view public.api_restaurant_comparison is
    'One-row-per-restaurant comparison metrics, including the latest scored inspection and the recent routine-inspection average; peer counts exclude the restaurant itself.';

drop view if exists public.api_restaurant_risk_profile;

create view public.api_restaurant_risk_profile
with (security_invoker = true)
as
with base as (
    select
        comparison.snapshot_id,
        comparison.enrichment_id,
        comparison.data_as_of_date,
        comparison.camis,
        comparison.dba,
        comparison.boro,
        comparison.address,
        comparison.zipcode,
        comparison.cuisine_description,
        comparison.not_yet_inspected,
        comparison.has_data_quality_warning,
        comparison.latest_inspection_date,
        comparison.latest_inspection_type,
        comparison.latest_action,
        comparison.latest_grade,
        comparison.latest_inspection_status,
        comparison.days_since_last_inspection,
        comparison.latest_scored_inspection_date,
        comparison.latest_scored_inspection_type,
        comparison.latest_scored_score,
        comparison.latest_scored_grade,
        -- Kept under the v1 name so existing clients keep working; now always the
        -- latest *scored* inspection.
        comparison.latest_scored_score as latest_score,
        comparison.recent_routine_mean_score,
        comparison.recent_routine_count,
        comparison.inspection_count,
        comparison.scored_inspection_count,
        comparison.critical_inspection_count,
        comparison.critical_inspection_rate,
        comparison.graded_inspection_count,
        comparison.non_a_inspection_count,
        comparison.historical_non_a_rate,
        comparison.repeated_violation_code_count,
        comparison.nta_code,
        comparison.nta_name,
        recent_repeats.recent_repeated_code_count,
        routine_change.latest_routine_score,
        routine_change.previous_routine_score,
        case
            when routine_change.previous_routine_score is null then null
            else routine_change.latest_routine_score - routine_change.previous_routine_score
        end as routine_score_change,
        peer.peer_restaurant_count,
        peer.peer_routine_mean_score,
        peer.peer_share_with_better_average
    from public.api_restaurant_comparison comparison
    left join lateral (
        -- Codes cited in at least two of the three most recent scored inspections.
        -- A fixed window keeps restaurants with long histories comparable.
        select count(*) as recent_repeated_code_count
        from (
            select v.violation_code
            from (
                select i.snapshot_id, i.inspection_id
                from public.inspections i
                where i.snapshot_id = comparison.snapshot_id
                  and i.camis = comparison.camis
                  and i.score is not null
                  and i.inspection_type not like 'Inter-Agency Task Force%'
                order by i.inspection_date desc, i.inspection_id desc
                limit 3
            ) recent
            join public.violations v using (snapshot_id, inspection_id)
            group by v.violation_code
            having count(distinct recent.inspection_id) >= 2
        ) repeated
    ) recent_repeats on true
    left join lateral (
        select
            max(routine.score) filter (where routine.recency_rank = 1) as latest_routine_score,
            max(routine.score) filter (where routine.recency_rank = 2) as previous_routine_score
        from (
            select
                i.score,
                row_number() over (
                    order by i.inspection_date desc, i.inspection_id desc
                ) as recency_rank
            from public.inspections i
            where i.snapshot_id = comparison.snapshot_id
              and i.camis = comparison.camis
              and i.score is not null
              and i.inspection_type in (
                  'Cycle Inspection / Initial Inspection',
                  'Pre-permit (Operational) / Initial Inspection'
              )
            order by i.inspection_date desc, i.inspection_id desc
            limit 2
        ) routine
    ) routine_change on true
    left join lateral (
        -- Context only: other same-cuisine restaurants in the same 2020 NTA, each
        -- summarized by its own recent routine average (restaurant-weighted, so
        -- frequently inspected peers do not dominate).
        select
            count(*) as peer_restaurant_count,
            round(avg(peer_scores.mean_score)::numeric, 2) as peer_routine_mean_score,
            round(
                avg((peer_scores.mean_score < comparison.recent_routine_mean_score)::int)::numeric,
                4
            ) as peer_share_with_better_average
        from public.bridge_restaurant_nta2020 peer_bridge
        join public.restaurants peer_restaurant
          on peer_restaurant.snapshot_id = peer_bridge.restaurant_snapshot_id
         and peer_restaurant.camis = peer_bridge.camis
        cross join lateral (
            select avg(recent.score) as mean_score
            from (
                select i.score
                from public.inspections i
                where i.snapshot_id = peer_restaurant.snapshot_id
                  and i.camis = peer_restaurant.camis
                  and i.score is not null
                  and i.inspection_type in (
                      'Cycle Inspection / Initial Inspection',
                      'Pre-permit (Operational) / Initial Inspection'
                  )
                order by i.inspection_date desc, i.inspection_id desc
                limit 3
            ) recent
        ) peer_scores
        where peer_bridge.restaurant_snapshot_id = comparison.snapshot_id
          and peer_bridge.enrichment_id = comparison.enrichment_id
          and peer_bridge.nta_code = comparison.nta_code
          and peer_bridge.match_status = 'matched'
          and peer_restaurant.cuisine_description = comparison.cuisine_description
          and peer_restaurant.camis <> comparison.camis
          and peer_scores.mean_score is not null
    ) peer on comparison.nta_code is not null
              and comparison.cuisine_description is not null
),
components as (
    select
        base.*,
        case
            when recent_routine_count = 0 then null
            else round(45 * least(recent_routine_mean_score, 28) / 28.0, 1)
        end as routine_average_points,
        case
            when latest_scored_score is null then null
            else round(25 * least(latest_scored_score, 28) / 28.0, 1)
        end as latest_scored_points,
        case
            when coalesce(graded_inspection_count, 0) = 0 then null
            else round(20 * historical_non_a_rate, 1)
        end as non_a_share_points,
        case
            when scored_inspection_count < 2 then null
            else round(10 * least(recent_repeated_code_count, 3) / 3.0, 1)
        end as recent_repeat_points
    from base
),
weighted as (
    select
        components.*,
        coalesce(routine_average_points, 0)
          + coalesce(latest_scored_points, 0)
          + coalesce(non_a_share_points, 0)
          + coalesce(recent_repeat_points, 0) as raw_risk_points,
        (case when routine_average_points is not null then 45 else 0 end)
          + (case when latest_scored_points is not null then 25 else 0 end)
          + (case when non_a_share_points is not null then 20 else 0 end)
          + (case when recent_repeat_points is not null then 10 else 0 end)
          as available_weight
    from components
),
scored as (
    select
        weighted.*,
        case
            when available_weight = 0 then null
            else round(raw_risk_points * 100.0 / available_weight)::integer
        end as risk_score,
        case
            when available_weight = 100 and recent_routine_count >= 2 then 'high'
            when available_weight >= 70 and scored_inspection_count >= 2 then 'moderate'
            else 'limited'
        end as evidence_confidence
    from weighted
)
select
    scored.*,
    case
        when risk_score is null then 'unavailable'
        when evidence_confidence = 'limited' then 'insufficient_evidence'
        when risk_score < 25 then 'low'
        when risk_score < 50 then 'watch'
        when risk_score < 75 then 'elevated'
        else 'high'
    end as risk_band,
    jsonb_build_array(
        jsonb_build_object(
            'id', 'routine_average',
            'label', 'Recent routine inspection average',
            'description', 'Average score of up to three latest routine initial inspections; 28 (C threshold) earns full points.',
            'points', routine_average_points,
            'maxPoints', 45,
            'available', routine_average_points is not null
        ),
        jsonb_build_object(
            'id', 'latest_scored',
            'label', 'Latest scored inspection',
            'description', 'Most recent sanitary inspection that received a score; unscored and task-force visits are skipped.',
            'points', latest_scored_points,
            'maxPoints', 25,
            'available', latest_scored_points is not null
        ),
        jsonb_build_object(
            'id', 'non_a_share',
            'label', 'Historical non-A grades',
            'description', 'B or C grades divided by all A, B, or C grades.',
            'points', non_a_share_points,
            'maxPoints', 20,
            'available', non_a_share_points is not null
        ),
        jsonb_build_object(
            'id', 'recent_repeats',
            'label', 'Recently repeated violations',
            'description', 'Violation codes cited in at least two of the last three scored inspections.',
            'points', recent_repeat_points,
            'maxPoints', 10,
            'available', recent_repeat_points is not null
        )
    ) as risk_components,
    'risk_rules_v2_2026_11'::text as methodology_version,
    false as is_predictive
from scored;

revoke all on table public.api_restaurant_risk_profile
from public, anon, authenticated;

grant select on table public.api_restaurant_risk_profile to service_role;

comment on view public.api_restaurant_risk_profile is
    'Risk rules v2: back-tested inspection triage score; not a prediction of a specific inspection and not a food-safety statement.';
