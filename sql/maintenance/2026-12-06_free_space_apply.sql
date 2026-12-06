-- DELETES PRODUCTION DATA. Run only after the owner approved the preview
-- (2026-12-06_free_space_preview.sql). One transaction: any error rolls everything back.
--
-- A. Superseded enrichment 20261109T214341Z. The serving views read only the latest
--    enrichment (20261110T031004Z, loaded an hour later on the same restaurant snapshot).
-- B. Retired Stage 13-15 Market Trend pipeline tables. The Market Trends page reads the
--    static board JSON (market-trend-board.yml) and the weekly-market-trends workflow that
--    filled these tables is manual-only. Tables, views and grants stay; only rows go.
--
-- Afterwards run 2026-12-06_free_space_vacuum.sql (VACUUM cannot run inside a transaction).

begin;

do $$
declare
    v_latest text;
begin
    select enrichment_id into v_latest
    from public.loaded_enrichments
    order by loaded_at_utc desc, enrichment_id desc
    limit 1;
    if v_latest is null or v_latest = '20261109T214341Z' then
        raise exception 'Refusing: 20261109T214341Z is the latest enrichment (latest=%)', v_latest;
    end if;
end $$;

-- B first: the retired tables are the only ones that reference the old enrichment's NTAs.
truncate table
    public.trend_snapshot_evidence,
    public.trend_snapshots,
    public.market_signal_observations,
    private_market_trends.business_event_cluster_documents,
    private_market_trends.business_event_clusters,
    private_market_trends.document_candidate_mentions,
    private_market_trends.candidate_weekly_metrics,
    private_market_trends.trend_evaluations,
    private_market_trends.discovery_candidate_cards,
    private_market_trends.trend_promotion_log,
    private_market_trends.candidate_topic_aliases,
    private_market_trends.candidate_topics,
    private_market_trends.market_trend_cards,
    private_market_trends.trend_definitions,
    private_market_trends.discovery_source_runs,
    private_market_trends.market_trend_weekly_runs,
    private_market_trends.loaded_market_trend_runs,
    public.source_documents
    restrict;

-- A: children before parents.
delete from public.mart_nta_restaurant_kpi where enrichment_id = '20261109T214341Z';
delete from public.restaurant_dining_out_matches where enrichment_id = '20261109T214341Z';
delete from public.bridge_restaurant_nta2020 where enrichment_id = '20261109T214341Z';
delete from public.dining_out_locations where enrichment_id = '20261109T214341Z';
delete from public.fact_acs_tract where enrichment_id = '20261109T214341Z';
delete from public.ref_census_tract_nta2020 where enrichment_id = '20261109T214341Z';
delete from public.ref_nta2020 where enrichment_id = '20261109T214341Z';
delete from public.loaded_enrichments where enrichment_id = '20261109T214341Z';

commit;
