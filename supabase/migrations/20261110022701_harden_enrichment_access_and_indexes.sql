-- Close a pre-existing SECURITY DEFINER RPC surface while preserving its event trigger.
-- The conditional keeps fresh local environments compatible when the helper is absent.
do $$
begin
    if to_regprocedure('public.rls_auto_enable()') is not null then
        execute
            'revoke execute on function public.rls_auto_enable() '
            'from public, anon, authenticated';
    end if;
end
$$;

-- Cover every enrichment foreign key in its declared column order.
create index if not exists bridge_restaurant_nta2020_restaurant_fk_idx
    on public.bridge_restaurant_nta2020 (restaurant_snapshot_id, camis);
create index if not exists loaded_enrichments_restaurant_snapshot_fk_idx
    on public.loaded_enrichments (restaurant_snapshot_id);
create index if not exists mart_nta_restaurant_kpi_nta_fk_idx
    on public.mart_nta_restaurant_kpi (enrichment_id, nta_code);
create index if not exists restaurant_dining_out_matches_location_fk_idx
    on public.restaurant_dining_out_matches (enrichment_id, location_id);

