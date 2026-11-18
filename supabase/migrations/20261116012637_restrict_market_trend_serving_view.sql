-- Supabase's DDL event trigger applies broad default view grants after creation.
-- Reassert least privilege in a later migration so the public contract is select-only.
revoke all on table public.market_trend_cards_api from public, anon, authenticated;
grant select on table public.market_trend_cards_api to anon, authenticated;

