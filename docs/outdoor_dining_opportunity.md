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

## Definitions (single source: `supabase/migrations/20261124230000_outdoor_dining_opportunity.sql`)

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

## Adoption score (`outdoor_adoption_v1_2026_11`)

Candidates are ranked by a 0–100 adoption score: how closely a restaurant resembles the
restaurants that went on to obtain a Dining Out license. It is not eligibility, demand or
profitability.

| Component | Points | Value on 0..1 |
|---|---|---|
| Cuisine fit | 45 | citywide outdoor rate of the cuisine (shrunk, prior 20) / city rate, capped at 3× |
| Neighborhood rate | 25 | NTA outdoor rate / city rate, capped at 3× |
| Street cluster | 25 | outdoor restaurants within 250 m, capped at 5 |
| Same cuisine here | 5 | same cuisine in the same NTA (self excluded, shrunk) / city rate, capped at 3× |

Gate: when five or more restaurants share an address (food hall, mall, airport) the score is
halved. As a weighted point it swamped the ranking (almost every restaurant passes it), while
the group itself adopted at 0.0–0.7%.

Bands: low < 25, moderate < 50, high < 75, very high ≥ 75. Missing components leave the
denominator, never count as zero.

Flags (not scored): `possible_same_site` (an outdoor restaurant within 10 m or in the same
BIN, a probable missed license match), `stale_record` (no inspection in 730 days).

### Back-test (`src/outdoor_dining_backtest.py`, `reports/outdoor_dining_backtest.json`)

Features are measured at a cutoff date using only licenses issued and inspections before it;
the outcome is a license issued within the next 180 days. Rates are indexed to the city rate at
the same cutoff so the scale does not drift as adoption grows. Weights are a logistic fit at
2025-10-01, normalized to 100 points.

| Cutoff | Role | Restaurants | Adopters | AUC | Top 5% lift | Bands 0–24 / 25–49 / 50–74 / 75–100 |
|---|---|---|---|---|---|---|
| 2025-10-01 | fit | 22,376 | 357 | 0.834 | 5.5× | 0.3% / 2.3% / 5.4% / 11.5% |
| 2026-01-01 | holdout | 23,550 | 821 | 0.820 | 5.9× | 0.8% / 3.9% / 10.2% / 22.1% |
| 2026-04-01 | holdout | 24,101 | 1,248 | 0.804 | 5.2× | 1.5% / 5.3% / 13.4% / 26.9% |

Equal weights (25 each) reach AUC 0.811 / 0.798, so the fitted weights add little accuracy;
they are kept because their bands are steeper. Same cuisine here has the best single AUC
(0.77) but overlaps the other two rates, which is why the fit leaves it 5 points. Inspection
grade (AUC 0.51) and restaurant tenure (0.50–0.54) did not help and are not scored.

Back-test limits: one license snapshot (lapsed licenses are not matched), survivor bias,
license issue dates may include renewals, and adoption surged in spring–summer 2026 when the
permanent program ramped up, so the absolute rates per band are period-specific.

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
- The score predicts adoption, which is not the same as a good business decision.
- Compliance is not assessed; every candidate is `not_assessed`.
- Dining Out has no CAMIS; matching is probabilistic and only `auto_accepted` counts.
- One license snapshot: no history of openings, expirations or seasonality.
- The DOHMH roster includes counter-service places (coffee, bakeries) that may not want seating.

## Deploying

1. Apply `20261124230000_outdoor_dining_opportunity.sql` (adds two tables, two indexes, three views).
2. Apply `20261125040000_outdoor_dining_candidates_mart.sql`. It adds `mart_outdoor_dining_candidates`,
   a precomputed copy of `api_outdoor_dining_candidates`, and fills it during the migration.
3. Deploy the `restaurant-comparison` Edge Function.
4. Rebuild and deploy the site bundle (`make trend-dashboard`).

### Candidate mart

The live candidate view computes inspection, distance and score lookups for every candidate
in the NTA. In production the largest NTA (MN0502, about 1,800 candidates) took about 8 s and
hit the API statement timeout (HTTP 502). `action=outdoor_candidates` now reads the mart, which
is indexed on `(nta_code, adoption_score desc)`.

After each core snapshot, enrichment or compliance load, refresh it:

```bash
python -m src.refresh_serving_marts            # risk triage mart and outdoor candidate mart
python -m src.refresh_serving_marts --only outdoor
```

If the mart was built from a different snapshot or enrichment than `api_outdoor_dining_nta`,
or has no rows for an NTA that has candidates, the Edge Function falls back to the live view.
The response says which source it used in `candidateSource` (`precomputed` or `live`), and
gives `candidatesRefreshedAt`.
