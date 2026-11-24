# Outdoor Dining Opportunity Analyzer (v1, market view)

v1 answers a market question with existing free NYC open data: in which 2020 NTAs is outdoor
dining already common, and which restaurants there do not hold an active Dining Out NYC license
yet? It is supply-side evidence. It does not measure demand and does not decide whether a
storefront is legally eligible for sidewalk or roadway seating.

Whether the mentor wants this market view or a per-restaurant compliance check is still open. v1
builds the market view and leaves a compliance slot in the same API, so either framing can be
completed without breaking the contract.

## Product contract

```text
GET /functions/v1/restaurant-comparison?action=outdoor
GET /functions/v1/restaurant-comparison?action=outdoor_candidates&nta=<NTA code, e.g. MN0303>
```

`outdoor` returns every NTA with restaurants, its tier, and the compliance check catalogue.
`outdoor_candidates` returns one NTA summary and up to 200 restaurants without a Dining Out
match. Both read service-role-only `security_invoker` views through the Edge Function.

The portal page is `tools/restaurant/?tool=outdoor` (tab 05), with `&nta=<code>` deep links.

## Definitions (single source: `supabase/migrations/20261124210000_outdoor_dining_opportunity.sql`)

| Term | Definition |
|---|---|
| Restaurant count | Distinct CAMIS spatially matched to the NTA (`matched` or `ambiguous_boundary`); same rule as `mart_nta_restaurant_kpi.restaurant_count`. |
| Outdoor | At least one `auto_accepted` match to an active Dining Out license; same rule as `outdoor_restaurant_count`. |
| Pending review | Only `needs_review` matches. Excluded from both the outdoor count and the candidate list. |
| Penetration | outdoor / restaurant count. |
| Tier | Wilson 95% interval vs. the citywide rate: `high` if the lower bound is above it, `low` if the upper bound is below it, else `typical`; `insufficient_sample` under 30 restaurants. |
| Candidate | Restaurant in the NTA with no Dining Out match at all. |
| Outdoor within 100 m | Outdoor restaurants within 100 m straight-line distance of the candidate's geocoded point (city-wide, not limited to the NTA). |
| Same-cuisine share | Outdoor share among restaurants of the same DOHMH cuisine in the same NTA. |

Candidates are ordered by outdoor peers within 100 m, then by same-cuisine share. This is an
ordering with visible reasons, not a score, and it has no back-test.

## Compliance slot

`ref_outdoor_dining_compliance_checks` lists six checks and the free data each would need:

| Check | Data needed | Status |
|---|---|---|
| Sidewalk width and clear path | NYC Planimetric sidewalk polygons | data not loaded |
| Street furniture clearances | Hydrants, street trees, subway entrances, bus stops | data not loaded |
| Roadway seating eligibility | DOT bus lanes, bike routes, LION, parking regulations | data not loaded |
| Zoning district | DCP zoning districts / MapPLUTO | data not loaded |
| Historic district review | LPC historic districts and landmarks | data not loaded |
| Ground-floor street frontage | No reliable open dataset | manual only |

`fact_outdoor_dining_compliance (restaurant_snapshot_id, camis, check_id, result, evidence,
source_version)` is created empty. When a compliance pipeline writes rows, each candidate's
`compliance_status` changes from `not_assessed` to `partially_assessed`, `likely_eligible` or
`likely_ineligible` with no API or UI change. The rule thresholds must be confirmed against the
current Dining Out NYC rules before any check is automated.

## Local run on a snapshot

The local runner does not reimplement the logic. It applies every migration to a throwaway
embedded PostgreSQL (`pgserver`), loads one validated transform snapshot and its enrichment bundle,
and reads the same views. It also checks the counts against `mart_nta_restaurant_kpi`.

```bash
make outdoor-dining SNAPSHOT_DIR=data/staging/<snapshot_id> \
    ENRICHMENT_DIR=data/enrichment/staging/<enrichment_id>
```

Outputs: `reports/outdoor_dining_opportunity_v1.json` (summary, top above-rate NTAs with their
first candidates, consistency check) and `output/outdoor_dining/*.csv` (all NTAs, all candidates
in above-rate NTAs).

## Limitations

- Supply only: no foot traffic, weather, revenue, rent, reviews or customer data.
- Compliance is not assessed; every candidate is `not_assessed`.
- Dining Out has no CAMIS; matching is probabilistic and only `auto_accepted` counts.
- One license snapshot: no history of openings, expirations or seasonality.
- The DOHMH roster includes counter-service places (coffee, bakeries) that may not want seating.

## Deploying

1. Apply `20261124210000_outdoor_dining_opportunity.sql` (adds two tables, two indexes, three views).
2. Deploy the `restaurant-comparison` Edge Function.
3. Rebuild and deploy the site bundle (`make trend-dashboard`).
