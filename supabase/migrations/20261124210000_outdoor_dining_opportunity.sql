-- Outdoor Dining Opportunity Analyzer v1 (market view).
--
-- Question answered: in which neighborhoods (2020 NTA) is outdoor dining already
-- common, and which restaurants there do not yet hold an active Dining Out NYC
-- license? This is supply-side evidence only. It says nothing about consumer
-- demand, and nothing about whether a given storefront is legally eligible.
--
-- Definitions
--   restaurant_count       distinct CAMIS spatially matched to the NTA
--                          (matched or ambiguous_boundary), same rule as
--                          mart_nta_restaurant_kpi.restaurant_count.
--   outdoor_count          of those, restaurants with at least one auto_accepted
--                          match to an active Dining Out license, same rule as
--                          mart_nta_restaurant_kpi.outdoor_restaurant_count.
--   pending_review_count   restaurants whose only Dining Out match is
--                          needs_review; excluded from both outdoor and candidate
--                          lists because their status is uncertain.
--   penetration            outdoor_count / restaurant_count.
--   penetration tier       Wilson 95% interval of the NTA penetration against the
--                          citywide penetration: high if the lower bound is above
--                          it, low if the upper bound is below it, otherwise
--                          typical; insufficient_sample below 30 restaurants.
--   candidate              restaurant in the NTA with no Dining Out match at all.
--   sidewalk / roadway     outdoor restaurants holding a Sidewalk or Roadway license
--                          (a restaurant can hold both).
--
-- Compliance (sidewalk width, clear path, roadway rules, zoning, landmarks) is
-- not assessed yet. The check catalogue and an empty per-restaurant result table
-- are created here so a later compliance pipeline can fill results without
-- changing the API: candidates report compliance_status = 'not_assessed' until
-- rows exist in fact_outdoor_dining_compliance.
--
-- All objects stay service-role-only; the browser reaches them through the
-- input-validating restaurant-comparison Edge Function.

create table if not exists public.ref_outdoor_dining_compliance_checks (
    check_id text primary key,
    display_order integer not null,
    label text not null,
    applies_to text not null,
    rule_summary text not null,
    candidate_data_source text not null,
    data_status text not null default 'data_not_loaded',
    constraint ref_outdoor_dining_compliance_checks_applies check (
        applies_to in ('sidewalk', 'roadway', 'both')
    ),
    constraint ref_outdoor_dining_compliance_checks_status check (
        data_status in ('data_not_loaded', 'loaded', 'manual_only')
    )
);

insert into public.ref_outdoor_dining_compliance_checks (
    check_id, display_order, label, applies_to, rule_summary, candidate_data_source, data_status
)
values
    (
        'sidewalk_clear_path', 1, 'Sidewalk width and clear path', 'sidewalk',
        'Seating must leave the pedestrian clear path required by the Dining Out NYC rules.',
        'NYC Planimetric sidewalk polygons (free open data); width must be derived per frontage.',
        'data_not_loaded'
    ),
    (
        'sidewalk_obstructions', 2, 'Street furniture clearances', 'sidewalk',
        'Required clearances from hydrants, tree pits, subway entrances, bus stops and similar.',
        'Hydrants, 2015 Street Tree Census, subway entrances, bus stop shelters (free open data).',
        'data_not_loaded'
    ),
    (
        'roadway_eligibility', 3, 'Roadway seating eligibility', 'roadway',
        'Curb lane must allow roadway seating (for example no bus lane, bus stop or travel lane).',
        'DOT bus lanes, bike routes, LION street centerline, parking regulations (free open data).',
        'data_not_loaded'
    ),
    (
        'zoning_district', 4, 'Zoning district', 'sidewalk',
        'Sidewalk cafe permissibility depends on the zoning district of the frontage.',
        'DCP zoning districts / MapPLUTO (free open data).',
        'data_not_loaded'
    ),
    (
        'landmark_district', 5, 'Historic district review', 'both',
        'Storefronts in LPC historic districts or individual landmarks may need design review.',
        'LPC Historic Districts and Individual Landmarks (free open data).',
        'data_not_loaded'
    ),
    (
        'ground_floor_frontage', 6, 'Ground-floor street frontage', 'both',
        'The business needs a ground-floor frontage on the street where seating is placed.',
        'No reliable open dataset; needs manual confirmation or a paid storefront source.',
        'manual_only'
    )
on conflict (check_id) do update set
    display_order = excluded.display_order,
    label = excluded.label,
    applies_to = excluded.applies_to,
    rule_summary = excluded.rule_summary,
    candidate_data_source = excluded.candidate_data_source;

create table if not exists public.fact_outdoor_dining_compliance (
    restaurant_snapshot_id text not null,
    camis text not null,
    check_id text not null,
    result text not null,
    evidence jsonb not null default '{}'::jsonb,
    source_version text not null,
    assessed_at_utc timestamptz not null default now(),
    constraint fact_outdoor_dining_compliance_pkey
        primary key (restaurant_snapshot_id, camis, check_id),
    constraint fact_outdoor_dining_compliance_restaurant_fkey
        foreign key (restaurant_snapshot_id, camis)
        references public.restaurants (snapshot_id, camis),
    constraint fact_outdoor_dining_compliance_check_fkey
        foreign key (check_id)
        references public.ref_outdoor_dining_compliance_checks (check_id),
    constraint fact_outdoor_dining_compliance_result check (
        result in ('pass', 'fail', 'unknown')
    )
);

alter table public.ref_outdoor_dining_compliance_checks enable row level security;
alter table public.fact_outdoor_dining_compliance enable row level security;
revoke all on table public.ref_outdoor_dining_compliance_checks from public, anon, authenticated;
revoke all on table public.fact_outdoor_dining_compliance from public, anon, authenticated;
grant select on table public.ref_outdoor_dining_compliance_checks to service_role;
grant select on table public.fact_outdoor_dining_compliance to service_role;

create index if not exists restaurant_dining_out_matches_camis_idx
    on public.restaurant_dining_out_matches (restaurant_snapshot_id, enrichment_id, camis)
    include (review_status);

create index if not exists bridge_restaurant_nta2020_nta_idx
    on public.bridge_restaurant_nta2020 (restaurant_snapshot_id, enrichment_id, nta_code)
    include (camis, match_status, latitude, longitude);

-- Per-restaurant outdoor status in the latest snapshot/enrichment pair.
create or replace view public.api_outdoor_dining_restaurant_status
with (security_invoker = true)
as
with data_version as (
    select snapshot_id, enrichment_id, data_as_of_date
    from public.api_data_version
    limit 1
),
match_rollup as (
    select
        m.camis,
        bool_or(m.review_status = 'auto_accepted') as has_accepted_match,
        bool_or(m.review_status = 'needs_review') as has_review_match,
        bool_or(m.review_status = 'auto_accepted' and l.license_type ilike 'sidewalk%')
            as has_sidewalk_license,
        bool_or(m.review_status = 'auto_accepted' and l.license_type ilike 'roadway%')
            as has_roadway_license
    from public.restaurant_dining_out_matches m
    join data_version v
      on m.restaurant_snapshot_id = v.snapshot_id
     and m.enrichment_id = v.enrichment_id
    left join public.dining_out_locations l
      on l.enrichment_id = m.enrichment_id
     and l.location_id = m.location_id
    group by m.camis
)
select
    v.snapshot_id,
    v.enrichment_id,
    v.data_as_of_date,
    b.nta_code,
    b.camis,
    b.latitude,
    b.longitude,
    case
        when coalesce(mr.has_accepted_match, false) then 'outdoor'
        when coalesce(mr.has_review_match, false) then 'pending_review'
        else 'none'
    end as outdoor_status,
    coalesce(mr.has_sidewalk_license, false) as has_sidewalk_license,
    coalesce(mr.has_roadway_license, false) as has_roadway_license
from public.bridge_restaurant_nta2020 b
join data_version v
  on b.restaurant_snapshot_id = v.snapshot_id
 and b.enrichment_id = v.enrichment_id
left join match_rollup mr on mr.camis = b.camis
where b.match_status in ('matched', 'ambiguous_boundary')
  and b.nta_code is not null;

revoke all on table public.api_outdoor_dining_restaurant_status
    from public, anon, authenticated;
grant select on table public.api_outdoor_dining_restaurant_status to service_role;

-- One row per NTA with at least one restaurant.
create or replace view public.api_outdoor_dining_nta
with (security_invoker = true)
as
with nta_counts as (
    select
        s.snapshot_id,
        s.enrichment_id,
        s.data_as_of_date,
        s.nta_code,
        count(*) as restaurant_count,
        count(*) filter (where s.outdoor_status = 'outdoor') as outdoor_count,
        count(*) filter (where s.outdoor_status = 'pending_review') as pending_review_count,
        count(*) filter (where s.outdoor_status = 'none') as candidate_count,
        count(*) filter (where s.has_sidewalk_license) as sidewalk_outdoor_count,
        count(*) filter (where s.has_roadway_license) as roadway_outdoor_count
    from public.api_outdoor_dining_restaurant_status s
    group by s.snapshot_id, s.enrichment_id, s.data_as_of_date, s.nta_code
),
labelled as (
    select
        c.*,
        n.nta_name,
        n.borough,
        n.nta_type
    from nta_counts c
    left join public.ref_nta2020 n
      on n.enrichment_id = c.enrichment_id
     and n.nta_code = c.nta_code
),
city as (
    select
        sum(outdoor_count)::double precision / nullif(sum(restaurant_count), 0)
            as city_penetration
    from nta_counts
),
borough as (
    select
        borough,
        sum(outdoor_count)::double precision / nullif(sum(restaurant_count), 0)
            as borough_penetration
    from labelled
    group by borough
),
scored as (
    select
        l.*,
        l.outdoor_count::double precision / nullif(l.restaurant_count, 0) as penetration,
        city.city_penetration,
        borough.borough_penetration,
        -- Wilson score interval, z = 1.96.
        (
            (l.outdoor_count::double precision / l.restaurant_count)
            + 3.8416 / (2 * l.restaurant_count)
            - 1.96 * sqrt(
                (l.outdoor_count::double precision / l.restaurant_count)
                * (1 - l.outdoor_count::double precision / l.restaurant_count)
                / l.restaurant_count
                + 3.8416 / (4 * l.restaurant_count::double precision ^ 2)
            )
        ) / (1 + 3.8416 / l.restaurant_count) as penetration_lower_95,
        (
            (l.outdoor_count::double precision / l.restaurant_count)
            + 3.8416 / (2 * l.restaurant_count)
            + 1.96 * sqrt(
                (l.outdoor_count::double precision / l.restaurant_count)
                * (1 - l.outdoor_count::double precision / l.restaurant_count)
                / l.restaurant_count
                + 3.8416 / (4 * l.restaurant_count::double precision ^ 2)
            )
        ) / (1 + 3.8416 / l.restaurant_count) as penetration_upper_95
    from labelled l
    cross join city
    left join borough on borough.borough is not distinct from l.borough
)
select
    snapshot_id,
    enrichment_id,
    data_as_of_date,
    nta_code,
    nta_name,
    borough,
    nta_type,
    restaurant_count,
    outdoor_count,
    pending_review_count,
    candidate_count,
    sidewalk_outdoor_count,
    roadway_outdoor_count,
    round(penetration::numeric, 4) as penetration,
    round(penetration_lower_95::numeric, 4) as penetration_lower_95,
    round(penetration_upper_95::numeric, 4) as penetration_upper_95,
    round(city_penetration::numeric, 4) as city_penetration,
    round(borough_penetration::numeric, 4) as borough_penetration,
    round((penetration / nullif(city_penetration, 0))::numeric, 2) as penetration_index,
    case
        when restaurant_count < 30 then 'insufficient_sample'
        when penetration_lower_95 > city_penetration then 'high'
        when penetration_upper_95 < city_penetration then 'low'
        else 'typical'
    end as penetration_tier
from scored;

revoke all on table public.api_outdoor_dining_nta from public, anon, authenticated;
grant select on table public.api_outdoor_dining_nta to service_role;

comment on view public.api_outdoor_dining_nta is
    'Outdoor dining penetration per 2020 NTA with Wilson 95% bounds and a tier against the citywide rate. Supply-side only.';
-- Restaurants with no Dining Out match, scored by how closely they resemble the
-- restaurants that adopted outdoor dining in the as-of back-test
-- (src/outdoor_dining_backtest.py, reports/outdoor_dining_backtest.json).
--
-- Adoption score 0-100 = sum of component points / points of available components.
-- Every component is on 0..1:
--   street_cluster            outdoor restaurants within 250 m, capped at 5
--   cuisine_fit               citywide outdoor rate of the cuisine / city rate, capped at 3x
--   neighborhood_cuisine_fit  same cuisine in the same NTA / city rate, capped at 3x
--   neighborhood_rate         NTA outdoor rate / city rate, capped at 3x
-- Gate: the score is halved when 5+ restaurants share the address (food hall, mall,
-- airport); those venues rarely have street frontage of their own.
-- Cuisine rates are shrunk toward the city (or NTA) rate with a prior of 20
-- restaurants. The score ranks likelihood of adopting; it is not eligibility,
-- demand or profitability.
--
-- Points 25/45/5/25 are the logistic fit at cutoff 2025-10-01 (180-day horizon).
-- Holdouts: AUC 0.820 (2026-01-01) and 0.804 (2026-04-01); top 5% adopt at 5.2-5.9x
-- the base rate; bands 0-24/25-49/50-74/75-100 adopted at 1.5%/5.3%/13.4%/26.9%
-- against a 5.2% base rate at 2026-04-01. Same-cuisine-here has the best single AUC
-- (0.77) but overlaps cuisine fit and neighborhood rate, so the fit gives it 5 points.
create or replace view public.api_outdoor_dining_candidates
with (security_invoker = true)
as
with score_weights as (
    select *
    from (values
        ('street_cluster', 25),
        ('cuisine_fit', 45),
        ('neighborhood_cuisine_fit', 5),
        ('neighborhood_rate', 25)
    ) as weight (component_id, max_points)
),
status as (
    select
        s.*,
        coalesce(nullif(trim(r.cuisine_description), ''), 'Unknown') as cuisine_group,
        upper(concat_ws('|', trim(r.building), trim(r.street), trim(r.zipcode))) as address_key
    from public.api_outdoor_dining_restaurant_status s
    join public.restaurants r
      on r.snapshot_id = s.snapshot_id
     and r.camis = s.camis
),
city as (
    select avg((outdoor_status = 'outdoor')::int)::double precision as city_rate from status
),
outdoor_points as (
    select camis, latitude, longitude
    from status
    where outdoor_status = 'outdoor'
      and latitude is not null
      and longitude is not null
),
cuisine as (
    select
        cuisine_group,
        count(*) as cuisine_restaurant_count,
        count(*) filter (where outdoor_status = 'outdoor') as cuisine_outdoor_count
    from status
    group by cuisine_group
),
nta_cuisine as (
    select
        nta_code,
        cuisine_group,
        count(*) as cuisine_restaurant_count,
        count(*) filter (where outdoor_status = 'outdoor') as cuisine_outdoor_count
    from status
    group by nta_code, cuisine_group
),
address as (
    select address_key, count(*) as restaurants_at_address
    from status
    group by address_key
),
-- Buildings with an outdoor restaurant; BINs like 1000000 are placeholders.
outdoor_bins as (
    select distinct nullif(trim(r.bin), '') as bin
    from status s
    join public.restaurants r
      on r.snapshot_id = s.snapshot_id
     and r.camis = s.camis
    where s.outdoor_status = 'outdoor'
      and nullif(trim(r.bin), '') is not null
      and trim(r.bin) !~ '^[1-5]000000$'
),
check_count as (
    select count(*) as total_checks from public.ref_outdoor_dining_compliance_checks
),
candidate as (
    select
        s.snapshot_id,
        s.enrichment_id,
        s.data_as_of_date,
        s.nta_code,
        nta.nta_name,
        nta.borough,
        nta.penetration as nta_penetration,
        nta.penetration_tier as nta_penetration_tier,
        s.camis,
        r.dba,
        r.boro,
        nullif(concat_ws(' ', r.building, r.street), '') as address,
        r.zipcode,
        r.bin,
        r.cuisine_description,
        r.not_yet_inspected,
        latest.inspection_date as latest_inspection_date,
        latest.action as latest_action,
        graded.grade as latest_grade,
        case
            when latest.inspection_date is null then null
            else s.data_as_of_date - latest.inspection_date
        end as days_since_last_inspection,
        coalesce(nearby.nearby_outdoor_count_100m, 0) as nearby_outdoor_count_100m,
        coalesce(nearby.nearby_outdoor_count_250m, 0) as nearby_outdoor_count_250m,
        round(nearby.nearest_outdoor_meters::numeric, 0) as nearest_outdoor_meters,
        nc.cuisine_restaurant_count as same_cuisine_nta_restaurant_count,
        nc.cuisine_outdoor_count as same_cuisine_nta_outdoor_count,
        round(
            nc.cuisine_outdoor_count::numeric / nullif(nc.cuisine_restaurant_count, 0),
            4
        ) as same_cuisine_nta_outdoor_share,
        c.cuisine_restaurant_count as cuisine_city_restaurant_count,
        c.cuisine_outdoor_count as cuisine_city_outdoor_count,
        city.city_rate,
        (c.cuisine_outdoor_count + 20 * city.city_rate)
            / (c.cuisine_restaurant_count + 20) as cuisine_rate_shrunk,
        -- the candidate itself is in nc and is not outdoor, so n - 1 excludes it
        (nc.cuisine_outdoor_count + 20 * nta.penetration::double precision)
            / (nc.cuisine_restaurant_count - 1 + 20) as nta_cuisine_rate_shrunk,
        nta.penetration::double precision as nta_rate,
        coalesce(a.restaurants_at_address, 1) as restaurants_at_address,
        (
            coalesce(nearby.nearest_outdoor_meters, 1e9) <= 10
            or ob.bin is not null
        ) as possible_same_site,
        compliance.assessed_count,
        compliance.pass_count,
        compliance.fail_count,
        check_count.total_checks
    from status s
    join public.restaurants r
      on r.snapshot_id = s.snapshot_id
     and r.camis = s.camis
    join public.api_outdoor_dining_nta nta
      on nta.nta_code = s.nta_code
    cross join city
    cross join check_count
    left join cuisine c on c.cuisine_group = s.cuisine_group
    left join nta_cuisine nc
      on nc.nta_code = s.nta_code
     and nc.cuisine_group = s.cuisine_group
    left join address a on a.address_key = s.address_key
    left join outdoor_bins ob on ob.bin = nullif(trim(r.bin), '')
    left join lateral (
        select i.inspection_date, i.action
        from public.inspections i
        where i.snapshot_id = s.snapshot_id
          and i.camis = s.camis
          and i.inspection_date > date '1901-01-01'
        order by i.inspection_date desc, i.inspection_id desc
        limit 1
    ) latest on true
    left join lateral (
        select i.grade
        from public.inspections i
        where i.snapshot_id = s.snapshot_id
          and i.camis = s.camis
          and i.grade in ('A', 'B', 'C')
        order by i.inspection_date desc, i.inspection_id desc
        limit 1
    ) graded on true
    left join lateral (
        select
            count(*) filter (where d.meters <= 100) as nearby_outdoor_count_100m,
            count(*) filter (where d.meters <= 250) as nearby_outdoor_count_250m,
            min(d.meters) as nearest_outdoor_meters
        from (
            select
                2 * 6371000 * asin(sqrt(
                    power(sin(radians(p.latitude - s.latitude) / 2), 2)
                    + cos(radians(s.latitude)) * cos(radians(p.latitude))
                    * power(sin(radians(p.longitude - s.longitude) / 2), 2)
                )) as meters
            from outdoor_points p
            -- About 500 m box; nearest_outdoor_meters is null beyond it.
            where s.latitude is not null
              and p.latitude between s.latitude - 0.0045 and s.latitude + 0.0045
              and p.longitude between s.longitude - 0.006 and s.longitude + 0.006
        ) d
    ) nearby on true
    left join lateral (
        select
            count(*) as assessed_count,
            count(*) filter (where f.result = 'pass') as pass_count,
            count(*) filter (where f.result = 'fail') as fail_count
        from public.fact_outdoor_dining_compliance f
        where f.restaurant_snapshot_id = s.snapshot_id
          and f.camis = s.camis
    ) compliance on true
    where s.outdoor_status = 'none'
),
component_values as (
    select
        candidate.camis,
        w.component_id,
        w.max_points,
        case w.component_id
            when 'street_cluster' then
                case when candidate.nearby_outdoor_count_250m is null then null
                     else least(candidate.nearby_outdoor_count_250m, 5) / 5.0 end
            when 'cuisine_fit' then
                least(candidate.cuisine_rate_shrunk / nullif(candidate.city_rate, 0), 3) / 3
            when 'neighborhood_cuisine_fit' then
                least(candidate.nta_cuisine_rate_shrunk / nullif(candidate.city_rate, 0), 3) / 3
            when 'neighborhood_rate' then
                least(candidate.nta_rate / nullif(candidate.city_rate, 0), 3) / 3
        end::double precision as value
    from candidate
    cross join score_weights w
),
scored as (
    select
        camis,
        100 * sum(value * max_points) filter (where value is not null)
            / nullif(sum(max_points) filter (where value is not null), 0) as weighted_score,
        jsonb_agg(
            jsonb_build_object(
                'id', component_id,
                'value', round(value::numeric, 3),
                'points', round((value * max_points)::numeric, 1),
                'maxPoints', max_points,
                'available', value is not null
            )
            order by max_points desc, component_id
        ) as score_components
    from component_values
    where max_points > 0
    group by camis
)
select
    candidate.snapshot_id,
    candidate.enrichment_id,
    candidate.data_as_of_date,
    candidate.nta_code,
    candidate.nta_name,
    candidate.borough,
    candidate.nta_penetration,
    candidate.nta_penetration_tier,
    candidate.camis,
    candidate.dba,
    candidate.boro,
    candidate.address,
    candidate.zipcode,
    candidate.cuisine_description,
    candidate.not_yet_inspected,
    candidate.latest_inspection_date,
    candidate.latest_action,
    candidate.latest_grade,
    candidate.days_since_last_inspection,
    candidate.nearby_outdoor_count_100m,
    candidate.nearby_outdoor_count_250m,
    candidate.nearest_outdoor_meters,
    candidate.same_cuisine_nta_restaurant_count,
    candidate.same_cuisine_nta_outdoor_count,
    candidate.same_cuisine_nta_outdoor_share,
    candidate.cuisine_city_restaurant_count,
    candidate.cuisine_city_outdoor_count,
    round(candidate.cuisine_rate_shrunk::numeric, 4) as cuisine_city_outdoor_rate,
    round(candidate.city_rate::numeric, 4) as city_penetration,
    candidate.restaurants_at_address,
    candidate.possible_same_site,
    coalesce(candidate.days_since_last_inspection > 730, false) as stale_record,
    candidate.restaurants_at_address >= 5 as shared_address_venue,
    final.adoption_score,
    case
        when final.adoption_score is null then 'unavailable'
        when final.adoption_score >= 75 then 'very_high'
        when final.adoption_score >= 50 then 'high'
        when final.adoption_score >= 25 then 'moderate'
        else 'low'
    end as adoption_band,
    scored.score_components,
    'outdoor_adoption_v1_2026_11'::text as score_version,
    case
        when candidate.assessed_count = 0 then 'not_assessed'
        when candidate.fail_count > 0 then 'likely_ineligible'
        when candidate.pass_count = candidate.total_checks then 'likely_eligible'
        else 'partially_assessed'
    end as compliance_status,
    candidate.assessed_count as compliance_checks_assessed,
    candidate.total_checks as compliance_checks_total
from candidate
left join scored using (camis)
cross join lateral (
    select round((
        scored.weighted_score
        * case when candidate.restaurants_at_address >= 5 then 0.5 else 1 end
    )::numeric, 1) as adoption_score
) final;

revoke all on table public.api_outdoor_dining_candidates from public, anon, authenticated;
grant select on table public.api_outdoor_dining_candidates to service_role;

comment on view public.api_outdoor_dining_candidates is
    'Restaurants without any Dining Out NYC match, with a back-tested 0-100 adoption score, its components, peer evidence and data-quality flags. Compliance is not_assessed until fact_outdoor_dining_compliance has rows.';
