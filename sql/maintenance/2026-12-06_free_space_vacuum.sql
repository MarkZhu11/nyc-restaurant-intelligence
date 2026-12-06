-- Return the space freed by 2026-12-06_free_space_apply.sql to the database size.
-- TRUNCATE frees its space at once; DELETE needs VACUUM FULL, which rewrites each table
-- (a few seconds each for these sizes; reads of that table wait meanwhile).
vacuum full public.bridge_restaurant_nta2020;
vacuum full public.restaurant_dining_out_matches;
vacuum full public.dining_out_locations;
vacuum full public.mart_nta_restaurant_kpi;
vacuum full public.fact_acs_tract;
vacuum full public.ref_census_tract_nta2020;
vacuum full public.ref_nta2020;
vacuum full public.loaded_enrichments;
analyze;
select pg_size_pretty(pg_database_size(current_database())) as database_size;
