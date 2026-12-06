# Restaurant Comparison Tool

Sprint 0 and Sprint 1 add a read-only serving contract and a responsive comparison frontend on top
of the validated core and enrichment snapshots. Sprint 2 adds production packaging, desktop/mobile
E2E coverage, request observability, CI, hosted delivery, and a bounded inspection-history query.
Sprint 3 retains this contract and adds the Inspection Risk Analyzer described in
[`inspection_risk_analyzer.md`](inspection_risk_analyzer.md).

## Architecture

```text
private RLS tables
  -> service-role-only security-invoker views
  -> public, input-validating Edge Function
  -> static browser application
```

The browser never receives a database password or service-role key. The Edge Function reads
`SUPABASE_URL` and `SUPABASE_SERVICE_ROLE_KEY` from the hosted Supabase runtime and only exposes the
documented search, comparison, and risk response shapes.

Successful and error responses include `Server-Timing` and `X-Request-ID` headers. The function
also writes one structured request summary to the Supabase function log without recording the
search text, CAMIS list, credentials, or response payload.

## Serving contract

The migration creates five views:

- `api_data_version`: committed core/enrichment IDs and the source `data_as_of_date`.
- `api_restaurant_search`: minimal restaurant-picker fields; inspection details load only after
  selection.
- `api_restaurant_comparison`: one row per restaurant with inspection, outdoor, NTA, ACS, and peer
  context.
- `api_restaurant_inspection_history`: the five most recent inspection events per restaurant.
- `api_restaurant_violation_patterns`: codes repeated across at least two distinct inspections.

All views use `security_invoker = true`. `anon`, `authenticated`, and `PUBLIC` have no privileges;
only `service_role` has `SELECT`.

Comparison aggregates are correlated to the selected CAMIS values, so a two-to-four restaurant
request does not scan and aggregate the entire violation snapshot. Inspection history begins from
the selected restaurants, retrieves at most six indexed events per CAMIS, and returns five; the
sixth event is used only to compute the oldest returned event's previous score correctly.

### HTTP API

The deployed function is available at:

```text
GET /functions/v1/restaurant-comparison?action=search&q=<query>&limit=12
GET /functions/v1/restaurant-comparison?action=compare&camis=<id1>,<id2>[,<id3>,<id4>]
GET /functions/v1/restaurant-comparison?action=risk&camis=<id>
```

Search accepts 2–80 normalized characters. Compare accepts two to four unique eight-digit CAMIS
identifiers. The function is read-only, applies timeouts and response caching, and does not return
upstream database error details. Risk accepts exactly one unique eight-digit CAMIS.

## Metric rules

- Latest inspection: greatest `inspection_date`, then deterministic `inspection_id` tie-break.
- Trend labels: score changes are described as improvement/worsening only when adjacent scored
  events belong to the same inspection program; different programs remain visible but unlabelled.
- Critical inspection rate: inspections with at least one `Critical` violation / inspections.
- Repeated violation: the same code in at least two distinct inspection events.
- Days since inspection: source `data_as_of_date - latest_inspection_date`, never the browser clock.
- Grade A share: A / valid A, B, or C inspection grades.
- Outdoor dining: only `auto_accepted` matches are confirmed; `needs_review` remains separate.
- Neighborhood metrics: latest `full_analytics_ready` enrichment joined through NTA 2020.
- Median household income: omitted because the available median is tract-level and cannot be
  summed or averaged into a valid NTA median.

Missing data remains `null` through the API and is shown as an em dash in the UI.

## Local frontend

The tool is served from the unified Restaurant Intelligence portal at
<https://nyc-restaurant-market-context.exoticskink4.chatgpt.site> (`tools/restaurant/?tool=comparison`).
The earlier standalone Sprint 2 site (`nyc-restaurant-comparison…`) is superseded.

Run the dependency-free static frontend:

```bash
npm run serve:web
```

Then open <http://localhost:4173>. `web/config.js` contains only the public Supabase project URL.

Run frontend unit tests with:

```bash
npm run test:web
```

Build the deployment directory and run deterministic Playwright workflows at desktop and mobile
breakpoints with:

```bash
npm run build:web
npm run test:e2e
```

The E2E suite mocks the public read-only API contract so CI does not depend on network availability.
The deployed API has a separate live smoke test covering search, comparison, invalid input, response
headers, and the current data version.

The frontend supports restaurant search, two-to-four-way comparison, latest grade and score,
inspection-grain rates, five-event score trends, repeated violation codes, Dining Out match status,
and NTA/ACS context. It includes responsive layouts, keyboard focus states, reduced-motion support,
explicit missing-data states, and metric limitations.

## Sprint 2 performance evidence

The first browser QA run exposed a roughly 6.1-second comparison request. Supabase correlated logs
showed an 18ms function boot but an approximately 6-second inspection-history Data API request: the
old view aggregated all current-snapshot violations before applying the selected CAMIS filter.

After migration `20261116024759_optimize_comparison_history_scope.sql`:

- the selected two-restaurant SQL plan uses `restaurants_pkey`,
  `inspections_restaurant_history_idx`, and the covering `violations_candidate_key` (which replaced `violations_inspection_cover_idx` on 2026-12-06);
- the alternative plan executes in milliseconds instead of scanning the full history population;
- five live API requests measured 1.70 seconds on the first request and 0.14–0.50 seconds on the
  following requests.
