-- Market Trend Validity Sprint: make supply semantics explicit and gate business inference.
-- Local migration only; do not apply remotely without review and authorization.
-- The base trend tables have not been published; this forward migration is expected to run empty.
set lock_timeout = '5s';
set statement_timeout = '30s';

alter table public.trend_snapshots
    drop constraint if exists trend_snapshots_bounds;
alter table public.trend_snapshots
    drop constraint if exists trend_snapshots_stage;

alter table public.trend_snapshots
    rename column competition_pressure to active_license_density_percentile;
alter table public.trend_snapshots
    rename column confidence to metric_confidence;

alter table public.trend_snapshots
    add column data_confidence double precision,
    add column business_inference_confidence double precision,
    add column market_opportunity_status text;

update public.trend_snapshots
set
    trend_stage = case trend_stage
        when 'emerging' then 'license_supply_activity_emerging'
        when 'accelerating' then 'license_supply_activity_accelerating'
        when 'established' then 'license_supply_activity_stable'
        when 'saturating' then 'license_supply_activity_saturating'
        when 'declining' then 'license_supply_activity_declining'
        else trend_stage
    end,
    data_confidence = greatest(metric_confidence, 0.95),
    business_inference_confidence = case
        when demand_momentum is null then 0.15
        else least(metric_confidence, 0.50)
    end,
    market_opportunity_status = 'insufficient_evidence';

alter table public.trend_snapshots
    alter column data_confidence set not null,
    alter column business_inference_confidence set not null,
    alter column market_opportunity_status set not null;

alter table public.trend_snapshots
    add constraint trend_snapshots_bounds check (
        persistence between 0 and 1
        and source_diversity >= 0
        and (geographic_spread is null or geographic_spread between 0 and 1)
        and (demand_momentum is null or demand_momentum between -1 and 1)
        and (supply_momentum is null or supply_momentum between -1 and 1)
        and (
            active_license_density_percentile is null
            or active_license_density_percentile between 0 and 1
        )
        and data_confidence between 0 and 1
        and metric_confidence between 0 and 1
        and business_inference_confidence between 0 and 1
        and (
            demand_momentum is not null
            or market_opportunity_status = 'insufficient_evidence'
        )
    ),
    add constraint trend_snapshots_stage check (
        trend_stage in (
            'license_supply_activity_emerging',
            'license_supply_activity_accelerating',
            'license_supply_activity_stable',
            'license_supply_activity_saturating',
            'license_supply_activity_declining',
            'insufficient_history',
            'insufficient_evidence'
        )
    ),
    add constraint trend_snapshots_opportunity_status check (
        market_opportunity_status in (
            'emerging_opportunity',
            'growing_but_competitive',
            'possible_saturation',
            'declining_attention',
            'insufficient_evidence'
        )
    );

comment on column public.trend_snapshots.active_license_density_percentile is
    'Percentile of active Dining Out license density; context only, not direct competition pressure.';
comment on column public.trend_snapshots.data_confidence is
    'Confidence in source integrity, structured extraction, and entity/geography matching.';
comment on column public.trend_snapshots.metric_confidence is
    'Confidence that the computed supply metric is stable for its stated scope and window.';
comment on column public.trend_snapshots.business_inference_confidence is
    'Confidence in broader business inference; intentionally low when consumer demand is unknown.';
comment on column public.trend_snapshots.market_opportunity_status is
    'Opportunity classification gated by demand and multi-sided evidence; unknown demand forces insufficient_evidence.';
