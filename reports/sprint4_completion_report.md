# Sprint 4 Completion Report — Customer Report Generator

Date: 2026-11-17  
Status: Complete and deployed

## Release

- Production: <https://nyc-restaurant-comparison.exoticskink4.chatgpt.site>
- Site title: `NYC Restaurant Intelligence Tools`
- Site version: 4
- Site deployment: `appgdep_6afc102e6e608191a923f62928b5a752`
- Git branch: `codex/sprint-4-report-generator`
- Tested source commit: `ba44c6ebda26ecbd4392e9a2497fd7b1a3fcf7db`
- Packaged Site source commit: `f5fb6e7e7e5e413a82f4d70aded7ffe8fe66f9d1`
- Edge Function: `restaurant-comparison`, version 4, active, public read-only
- Database migration: none; Sprint 4 reuses the existing comparison and risk serving views

## Delivered

Sprint 4 adds a third production workflow, Customer Report Generator, with three templates:

1. **Restaurant Health and Risk Profile** — one restaurant; inspection snapshot, explainable risk,
   recent history, repeated violations, and neighborhood context.
2. **Competitor Comparison Report** — two to four restaurants; selected-set leaders and side-by-side
   inspection, violation, outdoor dining, and neighborhood evidence.
3. **Neighborhood Market Profile** — one restaurant as a geographic anchor; NTA supply composition,
   inspection context, outdoor dining, demographics, and commute indicators.

Reports are semantic responsive HTML. The browser print flow applies a Letter-size stylesheet and
can save a client-ready PDF. Deterministic templates produce the prose; no generative model or
customer report persistence is involved.

## API contract

Health/Risk and Neighborhood reports use the new validating action:

```text
GET /functions/v1/restaurant-comparison?action=profile&camis=<8-digit CAMIS>
```

The action concurrently combines `api_restaurant_comparison`, `api_restaurant_risk_profile`,
`api_restaurant_inspection_history`, `api_restaurant_violation_patterns`, and `api_data_version`.
It returns one restaurant, one risk profile, seven explainable components, up to five inspection
events, repeated violation patterns, and version metadata. Competitor reports reuse the existing
`compare` action.

No new table or view was needed. All underlying views remain service-role-only, while the Edge
Function keeps the runtime service key server-side and exposes only validated GET/OPTIONS requests.

## Live validation

CAMIS `50043922`, JOE & JOHN'S PIZZERIA, was used as the primary production example on source data
dated 2026-10-30.

| Check | Result |
|---|---:|
| Valid `profile` request | 200, 7 components, 4 inspections, 2 repeated patterns |
| Two-CAMIS `profile` request | 400 |
| Seven-digit `profile` request | 400 |
| Risk API regression | 200 |
| Comparison API regression | 200 |
| CORS preflight | 204 |
| Health/Risk report | 40 / 100, Watch, High confidence |
| Competitor report | 2 selected restaurants rendered |
| Neighborhood report | Ridgewood, 66,747 population, 4.2 restaurants per 1,000 |

Edge logs recorded successful `profile`, `risk`, `compare`, and `preflight` actions with request IDs,
status, and duration. The valid profile application duration in the smoke test was 287.9 ms.

## Automated tests and browser QA

| Check | Result |
|---|---:|
| Python suite | 76 passed |
| Ruff check / format check | passed |
| Frontend unit tests | 14 passed |
| Playwright desktop/mobile workflows | 12 passed |
| Static production build | passed |
| Desktop production width | 1,440 / 1,440 client/scroll px |
| Mobile production width | 390 / 390 client/scroll px |

Built-in Browser production QA exercised all three reports against the deployed API. Every page
asset, search request, `profile` request, and `compare` request returned 200; no failed network
request or application console warning/error was observed there.

The standalone screenshot/PDF harness also had no failed request. It records one strict-CSP message
per newly opened page for a hosting-injected inline script; the repository HTML contains only external
scripts, the blocked injection is not required by the product, and the strict policy was not weakened.

Screenshots:

- `artifacts/browser/sprint4-report-desktop.jpg`
- `artifacts/browser/sprint4-report-mobile.jpg`

## PDF verification

The sample Restaurant Health and Risk Profile is:

- `output/pdf/sprint4_restaurant_health_risk_profile_sample.pdf`
- Letter, 2 pages, 356 KB
- no encryption, form fields, embedded JavaScript, or page rotation

Both pages were rendered to PNG at 150 DPI and visually inspected. Headers, tables, risk evidence,
inspection history, repeated violations, neighborhood context, and the limitations footer are fully
visible with no clipping or split table rows.

## Security and operational review

- Supabase health advisor: zero findings.
- Security advisor: INFO-only RLS-with-no-policy notices for intentionally backend-only tables.
- Performance advisor: INFO-only unused-index notices; Sprint 4 adds no database object or index.
- `profile` requires exactly one unique eight-digit CAMIS and returns a generic 404 when the current
  snapshot no longer contains the restaurant.
- Request logs contain action/status/duration and request ID, not search terms, CAMIS lists, response
  payloads, or credentials.
- Missing values remain unavailable; they are never converted to zero.

Advisor references:

- <https://supabase.com/docs/guides/database/database-linter?lint=0008_rls_enabled_no_policy>
- <https://supabase.com/docs/guides/database/database-linter?lint=0005_unused_index>

## Recommended Sprint 5

The next high-value step is report customization and delivery hardening rather than a fourth template:

1. add client name, analyst note, and optional section toggles without changing metric definitions;
2. add server-side report snapshots only if audit history or shareable immutable links are required;
3. add calibrated predictive risk only after a time-split evaluation beats the rules-only baseline;
4. then consider Location Opportunity or Market Gap tooling with an explicit demand proxy and
   validation plan, rather than inferring opportunity from density or HHI alone.
