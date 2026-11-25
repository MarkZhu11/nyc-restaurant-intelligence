-- Outdoor Dining Opportunity Analyzer: precomputed candidate list.
--
-- api_outdoor_dining_candidates computes the inspection, distance and score laterals for
-- every candidate of the requested NTA. In production the largest NTA (MN0502, about
-- 1,800 candidates) takes about 8 s and hits the API role's statement timeout, so the
-- Edge Function returned 502 for it.
--
-- mart_outdoor_dining_candidates is a refreshed copy of that view (same columns plus
-- refreshed_at_utc), so the endpoint only reads indexed rows. It is a plain table, the
-- same pattern as mart_restaurant_risk_current, so later view migrations are not
-- blocked. Refresh after each core snapshot, enrichment or compliance load with
--   python -m src.refresh_serving_marts
-- (or `set statement_timeout = '15min'; select public.refresh_outdoor_dining_candidates();`).
-- The Edge Function compares the mart's snapshot/enrichment with api_outdoor_dining_nta
-- and falls back to the live view when the mart is stale or empty for that NTA.
-- Backend-only: RLS on, client roles receive no grants.

set lock_timeout = '5s';

create table if not exists public.mart_outdoor_dining_candidates (
    like public.api_outdoor_dining_candidates
);

alter table public.mart_outdoor_dining_candidates
    add column if not exists refreshed_at_utc timestamptz not null default now();

do $$
begin
    if not exists (
        select 1
        from pg_constraint
        where conrelid = 'public.mart_outdoor_dining_candidates'::regclass
          and contype = 'p'
    ) then
        alter table public.mart_outdoor_dining_candidates
            add primary key (snapshot_id, enrichment_id, camis);
    end if;
end
$$;

create index if not exists mart_outdoor_dining_candidates_nta_idx
    on public.mart_outdoor_dining_candidates (nta_code, adoption_score desc nulls last);

alter table public.mart_outdoor_dining_candidates enable row level security;
revoke all on table public.mart_outdoor_dining_candidates from public, anon, authenticated;
grant select on table public.mart_outdoor_dining_candidates to service_role;

create or replace function public.refresh_outdoor_dining_candidates()
returns bigint
language plpgsql
set search_path = public
as $$
declare
    refreshed bigint;
begin
    delete from public.mart_outdoor_dining_candidates;
    -- Positional copy: the mart was created LIKE the view, plus refreshed_at_utc last.
    insert into public.mart_outdoor_dining_candidates
    select c.*, now()
    from public.api_outdoor_dining_candidates c;
    get diagnostics refreshed = row_count;
    return refreshed;
end;
$$;

revoke all on function public.refresh_outdoor_dining_candidates() from public, anon, authenticated;
grant execute on function public.refresh_outdoor_dining_candidates() to service_role;

-- Fill the mart now so the endpoint is fast as soon as this migration is applied.
set statement_timeout = '15min';
select public.refresh_outdoor_dining_candidates();
