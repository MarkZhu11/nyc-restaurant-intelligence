-- Weekly multi-trend registry, immutable run metadata, and read-only serving views.
set lock_timeout = '5s';
set statement_timeout = '30s';

create table if not exists private_market_trends.trend_definitions (
    trend_id text primary key,
    label text not null,
    description text not null,
    entity_type text not null,
    aliases jsonb not null,
    default_geographies jsonb not null,
    enabled_signals jsonb not null,
    minimum_history_weeks integer not null default 12,
    config_version integer not null,
    active boolean not null default true,
    updated_at timestamptz not null default now(),
    constraint trend_definitions_id check (trend_id ~ '^[a-z][a-z0-9_]{2,63}$'),
    constraint trend_definitions_arrays check (
        jsonb_typeof(aliases) = 'array'
        and jsonb_typeof(default_geographies) = 'array'
        and jsonb_typeof(enabled_signals) = 'array'
    ),
    constraint trend_definitions_history check (minimum_history_weeks between 4 and 104),
    constraint trend_definitions_config check (config_version > 0)
);

alter table private_market_trends.trend_definitions enable row level security;
revoke all on table private_market_trends.trend_definitions from public, anon, authenticated;
grant select on table private_market_trends.trend_definitions to anon, authenticated;

drop policy if exists "active trend definitions are readable"
    on private_market_trends.trend_definitions;
create policy "active trend definitions are readable"
    on private_market_trends.trend_definitions
    for select
    to anon, authenticated
    using (active);

insert into private_market_trends.trend_definitions (
    trend_id, label, description, entity_type, aliases, default_geographies,
    enabled_signals, minimum_history_weeks, config_version
) values
    (
        'matcha_cafe',
        'Matcha cafés',
        'Matcha café concepts, openings, menu adoption, and media attention.',
        'dish_and_business_concept',
        '["matcha", "matcha latte", "ceremonial matcha", "抹茶"]'::jsonb,
        '["NYC", "MN0201"]'::jsonb,
        '["supply_activity", "attention_momentum", "menu_adoption"]'::jsonb,
        12,
        1
    ),
    (
        'omakase',
        'Omakase',
        'Omakase restaurant openings, tasting-menu adoption, pricing, and attention.',
        'restaurant_and_menu_concept',
        '["omakase", "chef tasting", "tasting counter"]'::jsonb,
        '["NYC"]'::jsonb,
        '["supply_activity", "attention_momentum", "menu_adoption"]'::jsonb,
        12,
        1
    ),
    (
        'korean_fried_chicken',
        'Korean fried chicken',
        'Korean fried chicken openings, chain expansion, menus, and attention.',
        'dish_and_business_concept',
        '["korean fried chicken", "korean chicken", "치킨"]'::jsonb,
        '["NYC"]'::jsonb,
        '["supply_activity", "attention_momentum", "menu_adoption"]'::jsonb,
        12,
        1
    )
on conflict (trend_id) do update set
    label = excluded.label,
    description = excluded.description,
    entity_type = excluded.entity_type,
    aliases = excluded.aliases,
    default_geographies = excluded.default_geographies,
    enabled_signals = excluded.enabled_signals,
    minimum_history_weeks = excluded.minimum_history_weeks,
    config_version = excluded.config_version,
    active = true,
    updated_at = now();

create table if not exists private_market_trends.market_trend_weekly_runs (
    run_id text primary key,
    week_start date not null,
    week_end date not null,
    config_version integer not null,
    pipeline_version integer not null,
    status text not null,
    source_status jsonb not null,
    document_count integer not null,
    observation_count integer not null,
    published_card_count integer not null,
    model_provider text,
    run_manifest_hash text not null,
    started_at timestamptz not null,
    completed_at timestamptz,
    created_at timestamptz not null default now(),
    constraint market_trend_weekly_runs_id check (length(run_id) = 64),
    constraint market_trend_weekly_runs_manifest check (length(run_manifest_hash) = 64),
    constraint market_trend_weekly_runs_period check (
        week_end = week_start + 6
        and extract(isodow from week_start) = 1
    ),
    constraint market_trend_weekly_runs_versions check (
        config_version > 0 and pipeline_version > 0
    ),
    constraint market_trend_weekly_runs_counts check (
        document_count >= 0
        and observation_count >= 0
        and published_card_count >= 0
    ),
    constraint market_trend_weekly_runs_status check (
        status in ('running', 'validated', 'published', 'partial', 'failed')
    )
);

alter table private_market_trends.market_trend_weekly_runs enable row level security;
revoke all on table private_market_trends.market_trend_weekly_runs
    from public, anon, authenticated;

alter table private_market_trends.market_trend_cards
    add column if not exists trend_id text,
    add column if not exists week_start date,
    add column if not exists week_end date,
    add column if not exists decision_readiness text,
    add column if not exists freshness_status text,
    add column if not exists source_status jsonb;

update private_market_trends.market_trend_cards
set
    trend_id = coalesce(trend_id, entity_key),
    week_start = coalesce(week_start, date_trunc('week', as_of::timestamp)::date),
    week_end = coalesce(
        week_end,
        date_trunc('week', as_of::timestamp)::date + 6
    ),
    decision_readiness = coalesce(decision_readiness, 'early_research'),
    freshness_status = coalesce(freshness_status, 'current'),
    source_status = coalesce(source_status, '{}'::jsonb);

alter table private_market_trends.market_trend_cards
    alter column trend_id set not null,
    alter column week_start set not null,
    alter column week_end set not null,
    alter column decision_readiness set not null,
    alter column freshness_status set not null,
    alter column source_status set not null,
    add constraint market_trend_cards_definition_fkey
        foreign key (trend_id)
        references private_market_trends.trend_definitions (trend_id),
    add constraint market_trend_cards_week check (
        week_end = week_start + 6
        and extract(isodow from week_start) = 1
    ),
    add constraint market_trend_cards_readiness check (
        decision_readiness in (
            'not_ready', 'early_research', 'monitoring', 'decision_support_ready'
        )
    ),
    add constraint market_trend_cards_freshness check (
        freshness_status in ('current', 'stale', 'partial', 'failed')
    );

create index if not exists market_trend_cards_weekly_lookup_idx
    on private_market_trends.market_trend_cards (
        trend_id, geography_type, geography_id, week_end desc, published_at desc
    )
    where published_at is not null;

create or replace view public.market_trend_latest_api
with (security_invoker = true)
as
select distinct on (card.trend_id, card.geography_type, card.geography_id)
    card.card_id,
    card.trend_id,
    definition.label,
    definition.description,
    definition.entity_type,
    card.geography_type,
    card.geography_id,
    card.week_start,
    card.week_end,
    card.as_of,
    card.decision_readiness,
    card.market_opportunity_status,
    card.freshness_status,
    card.data_confidence,
    card.metric_confidence,
    card.business_inference_confidence,
    card.source_status,
    card.card_json,
    card.published_at
from private_market_trends.market_trend_cards card
join private_market_trends.trend_definitions definition
    on definition.trend_id = card.trend_id
where card.published_at is not null
  and definition.active
order by
    card.trend_id,
    card.geography_type,
    card.geography_id,
    card.week_end desc,
    card.published_at desc,
    card.card_id desc;

create or replace view public.market_trend_catalog_api
with (security_invoker = true)
as
select
    definition.trend_id,
    definition.label,
    definition.description,
    definition.entity_type,
    definition.default_geographies,
    definition.enabled_signals,
    definition.minimum_history_weeks,
    definition.config_version,
    latest.card_id,
    latest.geography_type,
    latest.geography_id,
    latest.week_start,
    latest.week_end,
    latest.decision_readiness,
    latest.market_opportunity_status,
    latest.freshness_status,
    latest.data_confidence,
    latest.metric_confidence,
    latest.business_inference_confidence,
    case when latest.card_id is null then 'awaiting_first_run' else 'published' end
        as tracking_status
from private_market_trends.trend_definitions definition
left join lateral (
    select card.*
    from private_market_trends.market_trend_cards card
    where card.trend_id = definition.trend_id
      and card.published_at is not null
    order by card.week_end desc, card.published_at desc, card.card_id desc
    limit 1
) latest on true
where definition.active;

create or replace view public.market_trend_history_api
with (security_invoker = true)
as
select
    card.card_id,
    card.trend_id,
    definition.label,
    card.geography_type,
    card.geography_id,
    card.week_start,
    card.week_end,
    card.decision_readiness,
    card.market_opportunity_status,
    card.freshness_status,
    card.data_confidence,
    card.metric_confidence,
    card.business_inference_confidence,
    card.card_json -> 'supply_activity' as supply_activity,
    card.card_json -> 'attention_momentum' as attention_momentum,
    card.card_json -> 'menu_adoption' as menu_adoption,
    card.card_json -> 'consumer_demand' as consumer_demand,
    card.published_at
from private_market_trends.market_trend_cards card
join private_market_trends.trend_definitions definition
    on definition.trend_id = card.trend_id
where card.published_at is not null
  and definition.active;

create or replace view public.market_trend_evidence_api
with (security_invoker = true)
as
select
    card.card_id,
    card.trend_id,
    card.geography_type,
    card.geography_id,
    card.week_end,
    evidence.ordinality::integer as evidence_order,
    evidence.item ->> 'dimension' as dimension,
    evidence.item ->> 'evidence_type' as evidence_type,
    evidence.item ->> 'title' as title,
    evidence.item ->> 'source' as source,
    evidence.item ->> 'published_at' as source_published_at,
    evidence.item ->> 'url' as url,
    evidence.item ->> 'scope' as scope
from private_market_trends.market_trend_cards card
cross join lateral jsonb_array_elements(card.card_json -> 'evidence')
    with ordinality as evidence(item, ordinality)
where card.published_at is not null;

comment on view public.market_trend_catalog_api is
    'Active configured trends with the latest publication state, including not-yet-observed topics.';
comment on view public.market_trend_latest_api is
    'Latest published weekly card for each trend and geography.';
comment on view public.market_trend_history_api is
    'Immutable published weekly card history for charts and comparisons.';
comment on view public.market_trend_evidence_api is
    'Traceable evidence links extracted only from reviewed published cards.';

