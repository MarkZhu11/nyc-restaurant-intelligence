-- Productized Market Trend serving contract.
-- Raw evidence and observations remain backend-only. Only reviewed cards are browser-readable.
set lock_timeout = '5s';
set statement_timeout = '30s';

alter table public.market_signal_observations
    alter column enrichment_id drop not null,
    add column if not exists event_type text,
    add column if not exists event_status text,
    add column if not exists geography_match_confidence double precision;

alter table public.market_signal_observations
    drop constraint if exists market_signal_observations_geography,
    add constraint market_signal_observations_geography check (
        (geography_type = 'NTA2020' and enrichment_id is not null)
        or (geography_type = 'city' and geography_id = 'NYC' and enrichment_id is null)
    ),
    add constraint market_signal_observations_geography_confidence check (
        geography_match_confidence is null
        or geography_match_confidence between 0 and 1
    );

create schema if not exists private_market_trends;
revoke all on schema private_market_trends from public;

create table if not exists private_market_trends.market_trend_cards (
    card_id text primary key,
    card_version integer not null,
    card_type text not null,
    entity_key text not null,
    geography_type text not null,
    geography_id text not null,
    as_of date not null,
    market_opportunity_status text not null,
    data_confidence double precision not null,
    metric_confidence double precision not null,
    business_inference_confidence double precision not null,
    card_json jsonb not null,
    content_hash text not null,
    source_run_ids jsonb not null,
    published_at timestamptz,
    created_at timestamptz not null default now(),
    constraint market_trend_cards_id_hash check (length(card_id) = 64),
    constraint market_trend_cards_content_hash check (length(content_hash) = 64),
    constraint market_trend_cards_confidence check (
        data_confidence between 0 and 1
        and metric_confidence between 0 and 1
        and business_inference_confidence between 0 and 1
    ),
    constraint market_trend_cards_opportunity check (
        market_opportunity_status in (
            'emerging_opportunity', 'growing_but_competitive', 'possible_saturation',
            'declining_attention', 'insufficient_evidence'
        )
    ),
    constraint market_trend_cards_unknown_demand_gate check (
        card_json -> 'consumer_demand' <> 'null'::jsonb
        or (
            market_opportunity_status = 'insufficient_evidence'
            and business_inference_confidence <= 0.25
        )
    )
);

create table if not exists private_market_trends.loaded_market_trend_runs (
    run_id text primary key,
    card_id text not null references private_market_trends.market_trend_cards (card_id),
    observation_count integer not null,
    snapshot_count integer not null,
    evidence_link_count integer not null,
    loaded_at timestamptz not null default now(),
    constraint loaded_market_trend_runs_hash check (length(run_id) = 64),
    constraint loaded_market_trend_runs_counts check (
        observation_count >= 0 and snapshot_count >= 0 and evidence_link_count >= 0
    )
);

create index if not exists market_trend_cards_latest_idx
    on private_market_trends.market_trend_cards (
        entity_key, geography_type, geography_id, as_of desc
    )
    where published_at is not null;

alter table private_market_trends.market_trend_cards enable row level security;
alter table private_market_trends.loaded_market_trend_runs enable row level security;

revoke all on table private_market_trends.market_trend_cards from public, anon, authenticated;
revoke all on table private_market_trends.loaded_market_trend_runs from public, anon, authenticated;

grant usage on schema private_market_trends to anon, authenticated;
grant select on table private_market_trends.market_trend_cards to anon, authenticated;

drop policy if exists "published cards are read only"
    on private_market_trends.market_trend_cards;
create policy "published cards are read only"
    on private_market_trends.market_trend_cards
    for select
    to anon, authenticated
    using (published_at is not null);

create or replace view public.market_trend_cards_api
with (security_invoker = true)
as
select
    card_id, card_version, card_type, entity_key, geography_type, geography_id,
    as_of, market_opportunity_status, data_confidence, metric_confidence,
    business_inference_confidence, card_json, published_at
from private_market_trends.market_trend_cards
where published_at is not null;

revoke all on table public.market_trend_cards_api from public;
grant select on table public.market_trend_cards_api to anon, authenticated;

comment on view public.market_trend_cards_api is
    'Read-only, security-invoker serving view for reviewed and published Trend Cards.';
comment on schema private_market_trends is
    'Backend-only Market Trend publication state; not exposed by the Data API schema list.';

