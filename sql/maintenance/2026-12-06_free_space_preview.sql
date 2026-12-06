-- READ-ONLY preview for 2026-12-06_free_space_apply.sql.
-- Run: npx supabase db query --remote --read-only -f sql/maintenance/2026-12-06_free_space_preview.sql
-- (or paste into the Supabase SQL editor). Changes nothing.

with latest as (
    select enrichment_id from public.loaded_enrichments
    order by loaded_at_utc desc, enrichment_id desc limit 1
)
select 'A. superseded enrichment rows' as part, t.table_name, t.rows
from (
    select 'loaded_enrichments' as table_name, count(*) as rows from public.loaded_enrichments where enrichment_id = '20261109T214341Z'
    union all select 'mart_nta_restaurant_kpi', count(*) from public.mart_nta_restaurant_kpi where enrichment_id = '20261109T214341Z'
    union all select 'restaurant_dining_out_matches', count(*) from public.restaurant_dining_out_matches where enrichment_id = '20261109T214341Z'
    union all select 'bridge_restaurant_nta2020', count(*) from public.bridge_restaurant_nta2020 where enrichment_id = '20261109T214341Z'
    union all select 'dining_out_locations', count(*) from public.dining_out_locations where enrichment_id = '20261109T214341Z'
    union all select 'fact_acs_tract', count(*) from public.fact_acs_tract where enrichment_id = '20261109T214341Z'
    union all select 'ref_census_tract_nta2020', count(*) from public.ref_census_tract_nta2020 where enrichment_id = '20261109T214341Z'
    union all select 'ref_nta2020', count(*) from public.ref_nta2020 where enrichment_id = '20261109T214341Z'
    union all select 'market_signal_observations (refs old enrichment)', count(*) from public.market_signal_observations where enrichment_id = '20261109T214341Z'
    union all select 'latest enrichment is ' || (select enrichment_id from latest), 0
) t
union all
select 'B. retired Stage 13-15 trend pipeline', format('%I.%I', schemaname, relname), n_live_tup
from pg_stat_user_tables
where schemaname = 'private_market_trends'
   or (schemaname = 'public' and relname in (
        'source_documents', 'market_signal_observations', 'trend_snapshots', 'trend_snapshot_evidence'))
order by 1, 2;
