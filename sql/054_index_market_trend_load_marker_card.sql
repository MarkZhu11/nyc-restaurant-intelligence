-- Cover the load-marker card foreign key reported by the Supabase performance advisor.
create index if not exists loaded_market_trend_runs_card_idx
    on private_market_trends.loaded_market_trend_runs (card_id);

