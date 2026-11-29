-- Inspection Risk Model (XGBoost) v1: a second, model-based view beside rules v2.
--
-- One published run = one scored artifact built by src/risk_model.py from one restaurant
-- snapshot and one enrichment bundle. Each score row holds the probability of 3 or more
-- critical violations at the restaurant's next routine inspection, its citywide percentile
-- and the SHAP drivers that explain it. The rules-based v2 score stays the primary index.
--
-- Same security boundary as the other restaurant views: RLS on, no browser grants, and the
-- API view is readable by service_role only (the Edge Function).
set lock_timeout = '5s';
set statement_timeout = '60s';

create schema if not exists private_risk_model;

create table if not exists private_risk_model.runs (
    run_id text primary key,
    model_version text not null,
    restaurant_snapshot_id text not null,
    enrichment_id text,
    as_of_date date not null,
    scored_restaurants integer not null,
    evaluation jsonb not null,
    feature_labels jsonb not null,
    published_at timestamptz,
    constraint risk_model_runs_run_id_format check (run_id ~ '^[0-9a-f]{64}$'),
    constraint risk_model_runs_counts check (scored_restaurants > 0)
);

create table if not exists private_risk_model.scores (
    run_id text not null references private_risk_model.runs (run_id) on delete cascade,
    camis text not null,
    probability double precision not null,
    percentile double precision not null,
    prior_scored_inspections integer not null,
    drivers jsonb not null,
    primary key (run_id, camis),
    constraint risk_model_scores_camis check (camis ~ '^\d{8}$'),
    constraint risk_model_scores_values check (
        probability between 0 and 1 and percentile between 0 and 100
        and prior_scored_inspections >= 1 and jsonb_typeof(drivers) = 'array'
    )
);

alter table private_risk_model.runs enable row level security;
alter table private_risk_model.scores enable row level security;

revoke all on schema private_risk_model from public, anon, authenticated;
revoke all on all tables in schema private_risk_model from public, anon, authenticated;
grant usage on schema private_risk_model to service_role;
grant select on table private_risk_model.runs to service_role;
grant select on table private_risk_model.scores to service_role;

drop policy if exists "service role reads published model runs" on private_risk_model.runs;
create policy "service role reads published model runs"
    on private_risk_model.runs
    for select to service_role
    using (published_at is not null);

drop policy if exists "service role reads published model scores" on private_risk_model.scores;
create policy "service role reads published model scores"
    on private_risk_model.scores
    for select to service_role
    using (
        exists (
            select 1 from private_risk_model.runs r
            where r.run_id = scores.run_id and r.published_at is not null
        )
    );

-- One row per restaurant from the latest published run. The Edge Function reads it with
-- camis=eq.<id>; the browser never reads it directly.
create or replace view public.api_restaurant_risk_model
with (security_invoker = true)
as
with latest as (
    select run_id, model_version, restaurant_snapshot_id, enrichment_id, as_of_date, evaluation
    from private_risk_model.runs
    where published_at is not null
    order by published_at desc, run_id desc
    limit 1
)
select
    s.camis,
    l.model_version,
    l.restaurant_snapshot_id,
    l.enrichment_id,
    l.as_of_date,
    s.probability,
    s.percentile,
    s.prior_scored_inspections,
    s.drivers,
    (l.evaluation -> 'labels' -> 'y_critical' ->> 'base_rate_test')::double precision
        as base_rate,
    (l.evaluation -> 'labels' -> 'y_critical' -> 'comparison_with_v2' ->> 'model_auc')
        ::double precision as test_auc,
    (l.evaluation -> 'labels' -> 'y_critical' -> 'comparison_with_v2' ->> 'v2_auc')
        ::double precision as v2_test_auc
from private_risk_model.scores s
join latest l using (run_id);

revoke all on table public.api_restaurant_risk_model from public, anon, authenticated;
grant select on table public.api_restaurant_risk_model to service_role;

comment on view public.api_restaurant_risk_model is
    'XGBoost probability of 3+ critical violations at the next routine inspection, with SHAP '
    'drivers. A second opinion beside rules v2, for review order only; not a safety finding.';
