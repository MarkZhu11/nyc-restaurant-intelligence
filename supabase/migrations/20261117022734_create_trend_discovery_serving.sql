-- Read-only Discovery serving contract over reviewed candidate-card projections.
set lock_timeout = '5s';
set statement_timeout = '30s';

grant usage on schema private_market_trends to anon, authenticated;
grant select on table private_market_trends.discovery_candidate_cards
    to anon, authenticated;

drop policy if exists "published discovery candidate cards are readable"
    on private_market_trends.discovery_candidate_cards;
create policy "published discovery candidate cards are readable"
    on private_market_trends.discovery_candidate_cards
    for select
    to anon, authenticated
    using (published_at is not null);

create or replace view public.trend_discovery_latest_api
with (security_invoker = true)
as
select distinct on (candidate_id)
    candidate_card_id,
    candidate_id,
    canonical_label,
    candidate_type,
    week_start,
    week_end,
    lifecycle_status,
    discovery_score,
    trend_confidence,
    sampling_frame_id,
    source_snapshot_id,
    card_json,
    published_at
from private_market_trends.discovery_candidate_cards
where published_at is not null
order by candidate_id, week_end desc, published_at desc, candidate_card_id desc;

create or replace view public.trend_discovery_history_api
with (security_invoker = true)
as
select
    candidate_card_id,
    candidate_id,
    canonical_label,
    candidate_type,
    week_start,
    week_end,
    lifecycle_status,
    discovery_score,
    trend_confidence,
    sampling_frame_id,
    source_snapshot_id,
    card_json,
    published_at
from private_market_trends.discovery_candidate_cards
where published_at is not null;

revoke all on table public.trend_discovery_latest_api
    from public, anon, authenticated;
revoke all on table public.trend_discovery_history_api
    from public, anon, authenticated;
grant select on table public.trend_discovery_latest_api to anon, authenticated;
grant select on table public.trend_discovery_history_api to anon, authenticated;

comment on view public.trend_discovery_latest_api is
    'Latest evidence-backed candidate cards ranked by Discovery Score in the client.';
comment on view public.trend_discovery_history_api is
    'Immutable candidate-card history for review and sampling-frame diagnostics.';
