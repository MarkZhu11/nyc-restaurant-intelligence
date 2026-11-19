-- Sprint 3: explainable current-state inspection risk triage.
--
-- This score is intentionally rules-based and non-predictive. Missing signals
-- are removed from the available weight instead of being treated as zero risk.
-- The view remains service-role-only and is exposed through the validating
-- restaurant-comparison Edge Function.

create or replace view public.api_restaurant_risk_profile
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
        comparison.has_data_quality_warning,
        comparison.latest_inspection_date,
        comparison.latest_inspection_type,
        comparison.latest_action,
        comparison.latest_score,
        comparison.latest_grade,
        comparison.latest_inspection_status,
        comparison.latest_violation_count,
        comparison.latest_critical_violation_count,
        comparison.days_since_last_inspection,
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
        comparison.peer_group_size,
        trend.recent_scored_score,
        trend.previous_scored_score,
        trend.recent_scored_date,
        trend.previous_scored_date,
        trend.recent_inspection_program,
        trend.previous_inspection_program,
        (
            trend.previous_scored_score is not null
            and trend.recent_inspection_program is not null
            and trend.recent_inspection_program = trend.previous_inspection_program
        ) as score_trend_comparable,
        case
            when trend.previous_scored_score is null then null
            else trend.recent_scored_score - trend.previous_scored_score
        end as recent_score_change,
        peer.peer_restaurant_count,
        peer.peer_inspection_count,
        peer.peer_critical_inspection_count,
        round(
            peer.peer_critical_inspection_count::numeric
            / nullif(peer.peer_inspection_count, 0),
            4
        ) as peer_critical_inspection_rate
    from public.api_restaurant_comparison comparison
    left join lateral (
        select
            max(scored.score) filter (where scored.recency_rank = 1) as recent_scored_score,
            max(scored.score) filter (where scored.recency_rank = 2) as previous_scored_score,
            max(scored.inspection_date) filter (where scored.recency_rank = 1)
                as recent_scored_date,
            max(scored.inspection_date) filter (where scored.recency_rank = 2)
                as previous_scored_date,
            max(scored.inspection_program) filter (where scored.recency_rank = 1)
                as recent_inspection_program,
            max(scored.inspection_program) filter (where scored.recency_rank = 2)
                as previous_inspection_program
        from (
            select
                candidate.score,
                candidate.inspection_date,
                split_part(candidate.inspection_type, ' / ', 1) as inspection_program,
                row_number() over (
                    order by candidate.inspection_date desc, candidate.inspection_id desc
                ) as recency_rank
            from public.inspections candidate
            where candidate.snapshot_id = comparison.snapshot_id
              and candidate.camis = comparison.camis
              and candidate.score is not null
            order by candidate.inspection_date desc, candidate.inspection_id desc
            limit 2
        ) scored
    ) trend on true
    left join lateral (
        select
            count(distinct peer_restaurant.camis) as peer_restaurant_count,
            count(*) as peer_inspection_count,
            count(*) filter (
                where exists (
                    select 1
                    from public.violations peer_violation
                    where peer_violation.snapshot_id = peer_inspection.snapshot_id
                      and peer_violation.inspection_id = peer_inspection.inspection_id
                      and lower(coalesce(peer_violation.critical_flag, '')) = 'critical'
                )
            ) as peer_critical_inspection_count
        from public.bridge_restaurant_nta2020 peer_bridge
        join public.restaurants peer_restaurant
          on peer_restaurant.snapshot_id = peer_bridge.restaurant_snapshot_id
         and peer_restaurant.camis = peer_bridge.camis
        join public.inspections peer_inspection
          on peer_inspection.snapshot_id = peer_restaurant.snapshot_id
         and peer_inspection.camis = peer_restaurant.camis
        where peer_bridge.restaurant_snapshot_id = comparison.snapshot_id
          and peer_bridge.enrichment_id = comparison.enrichment_id
          and peer_bridge.nta_code = comparison.nta_code
          and peer_bridge.match_status = 'matched'
          and peer_restaurant.cuisine_description = comparison.cuisine_description
          and peer_restaurant.camis <> comparison.camis
    ) peer on comparison.nta_code is not null
              and comparison.cuisine_description is not null
),
components as (
    select
        base.*,
        case
            when latest_score is null then null
            when latest_score <= 13 then 0
            when latest_score <= 27 then 15
            else 30
        end as latest_score_points,
        case
            when not score_trend_comparable then null
            when recent_score_change > 0 then 10
            else 0
        end as score_trend_points,
        case
            when inspection_count = 0 then null
            when critical_inspection_count = 0 then 0
            when critical_inspection_count = 1 then 7
            when critical_inspection_count = 2 then 13
            else 20
        end as critical_history_points,
        case
            when inspection_count = 0 then null
            else least(repeated_violation_code_count, 3) * 5
        end as repeated_violation_points,
        case
            when coalesce(graded_inspection_count, 0) = 0 then null
            else round(historical_non_a_rate * 10)::integer
        end as non_a_history_points,
        case
            when latest_inspection_date is null then null
            when days_since_last_inspection <= 180 then 0
            when days_since_last_inspection <= 365 then 2
            else 5
        end as inspection_recency_points,
        case
            when peer_restaurant_count < 5
              or peer_inspection_count = 0
              or critical_inspection_rate is null then null
            when critical_inspection_rate <= (
                peer_critical_inspection_count::numeric / nullif(peer_inspection_count, 0)
            ) then 0
            when critical_inspection_rate <= (
                peer_critical_inspection_count::numeric / nullif(peer_inspection_count, 0)
            ) + 0.10 then 5
            else 10
        end as peer_benchmark_points
    from base
),
weighted as (
    select
        components.*,
        coalesce(latest_score_points, 0)
          + coalesce(score_trend_points, 0)
          + coalesce(critical_history_points, 0)
          + coalesce(repeated_violation_points, 0)
          + coalesce(non_a_history_points, 0)
          + coalesce(inspection_recency_points, 0)
          + coalesce(peer_benchmark_points, 0) as raw_risk_points,
        (case when latest_score_points is not null then 30 else 0 end)
          + (case when score_trend_points is not null then 10 else 0 end)
          + (case when critical_history_points is not null then 20 else 0 end)
          + (case when repeated_violation_points is not null then 15 else 0 end)
          + (case when non_a_history_points is not null then 10 else 0 end)
          + (case when inspection_recency_points is not null then 5 else 0 end)
          + (case when peer_benchmark_points is not null then 10 else 0 end)
          as available_weight
    from components
),
scored as (
    select
        weighted.*,
        case
            when available_weight = 0 then null
            else least(100, round(raw_risk_points * 100.0 / available_weight))::integer
        end as risk_score
    from weighted
)
select
    scored.*,
    case
        when risk_score is null then 'unavailable'
        when risk_score < 25 then 'low'
        when risk_score < 50 then 'watch'
        when risk_score < 75 then 'elevated'
        else 'high'
    end as risk_band,
    case
        when available_weight >= 90 then 'high'
        when available_weight >= 70 then 'moderate'
        else 'limited'
    end as evidence_confidence,
    'risk_rules_v1_2026_11'::text as methodology_version,
    false as is_predictive
from scored;

revoke all on table public.api_restaurant_risk_profile
from public, anon, authenticated;

grant select on table public.api_restaurant_risk_profile to service_role;

comment on view public.api_restaurant_risk_profile is
    'Explainable current-state inspection triage score; not a prediction of future violations.';
