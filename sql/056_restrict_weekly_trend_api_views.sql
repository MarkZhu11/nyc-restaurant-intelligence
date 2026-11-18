-- Reassert least privilege after Supabase applies public-schema default grants.
revoke all on table public.market_trend_catalog_api from public, anon, authenticated;
revoke all on table public.market_trend_latest_api from public, anon, authenticated;
revoke all on table public.market_trend_history_api from public, anon, authenticated;
revoke all on table public.market_trend_evidence_api from public, anon, authenticated;

grant select on table public.market_trend_catalog_api to anon, authenticated;
grant select on table public.market_trend_latest_api to anon, authenticated;
grant select on table public.market_trend_history_api to anon, authenticated;
grant select on table public.market_trend_evidence_api to anon, authenticated;

