# Sprint 3 Completion Report — Inspection Risk Analyzer

Date: 2026-11-16  
Status: Complete and deployed

## Release

- Production: <https://nyc-restaurant-comparison.exoticskink4.chatgpt.site>
- Site title: `NYC Restaurant Intelligence Tools`
- Site version: 3
- Site deployment: `appgdep_6afb72fa7eec81919aedad09721fc58b`
- Git branch: `codex/sprint-3-risk-analyzer`
- Release commit: `a99cef0ec7916fff8205f97238cbf2abde97449a`
- Supabase migration: `20261116173606_create_inspection_risk_analyzer`
- Edge Function: `restaurant-comparison`, version 3, active, public read-only

## Delivered

Sprint 3 adds a second production workflow beside Restaurant Comparison:

1. Search and select exactly one current restaurant.
2. Retrieve a service-role-only risk profile through the validating Edge Function.
3. Display a normalized score, prioritization band, and evidence confidence.
4. Explain all seven rule components with observed values and points.
5. Show inspection, peer, neighborhood, methodology, and repeated-violation evidence.
6. Preserve an explicit statement that the score is current-state triage, not prediction or a
   food-safety conclusion.

The frontend remains dependency-free static HTML/CSS/JavaScript and shares search and data-version
contracts with the Comparison Tool.

## Rule contract

Methodology version: `risk_rules_v1_2026_11`.

| Component | Maximum points |
|---|---:|
| Latest inspection score | 30 |
| Recent comparable score direction | 10 |
| Critical violation history | 20 |
| Repeated violation codes | 15 |
| Historical non-A share | 10 |
| Inspection recency gap | 5 |
| Same-cuisine + NTA peer benchmark | 10 |

Unavailable evidence is excluded from `available_weight`; it is never converted to zero risk. The
display score is `round(raw_risk_points * 100 / available_weight)`. Bands are Low 0–24, Watch 25–49,
Elevated 50–74, and High 75–100. Confidence is High at 90–100 available weight, Moderate at 70–89,
and Limited below 70.

## Live result validation

The deployed API and frontend were validated with CAMIS `50043922`, JOE & JOHN'S PIZZERIA:

| Result | Value |
|---|---:|
| Normalized score | 40 / 100 |
| Band | Watch |
| Evidence confidence | High |
| Raw / available points | 40 / 100 |
| Latest score | 10, Grade A |
| Recent comparable change | improved by 18 points |
| Critical events | 4 of 4 |
| Repeated codes | 2 |
| Peer sample | 23 other restaurants |
| Restaurant vs peer critical rate | 100.0% vs 80.8% |

The example profile query executed in approximately 5.9 ms during SQL plan validation and used the
existing restaurant, inspection-history, violation-cover, bridge, and KPI indexes. No risk-specific
index was required.

## Test and QA evidence

| Check | Result |
|---|---:|
| Python test suite | 75 passed |
| Ruff check / format check | passed |
| Frontend unit tests | 9 passed |
| Playwright desktop/mobile workflows | 6 passed |
| Static production build | passed |
| Valid risk API request | 200 |
| Multiple-CAMIS risk request | 400 |
| Seven-digit CAMIS risk request | 400 |
| Comparison API regression | 200 |
| CORS preflight | 204 |

Built-in Browser production QA covered 1440×1000 desktop and 390×844 mobile. All site assets,
search requests, and risk requests returned 200 or cache-validating 304 responses. The mobile page
reported `clientWidth = scrollWidth = 390`, so no horizontal overflow was present.

No application JavaScript exceptions were observed. The built-in Browser records one CSP warning
because its own `codex-browser-sidebar-comments-root` overlay injects an inline style; the strict
site policy correctly blocks it. Application code no longer writes inline styles and the CSP was
not weakened with `unsafe-inline`.

Screenshots:

- `artifacts/browser/sprint3-risk-desktop.jpg`
- `artifacts/browser/sprint3-risk-mobile.jpg`

## Security and operations

- `api_restaurant_risk_profile` uses `security_invoker = true`.
- `PUBLIC`, `anon`, and `authenticated` have no view privileges; only `service_role` can select.
- The service-role key remains only in the Supabase runtime.
- The Edge Function accepts only GET/OPTIONS, validates one eight-digit CAMIS for risk, applies
  upstream timeouts, and does not expose upstream database errors.
- `Server-Timing` and `X-Request-ID` remain enabled; logs record action/status/duration without CAMIS
  lists, search strings, credentials, or payloads.
- Post-migration health advisors returned zero findings.
- Security advisors returned INFO-only RLS-with-no-policy notices for intentionally backend-only
  tables; performance advisors returned INFO-only unused-index notices. No new warning/error finding
  was introduced by the risk view.

Advisor references:

- <https://supabase.com/docs/guides/database/database-linter?lint=0008_rls_enabled_no_policy>
- <https://supabase.com/docs/guides/database/database-linter?lint=0005_unused_index>

## Known limits and next gate

The v1 weights are transparent product assumptions, not calibrated probabilities. A predictive v2
must first define a time-indexed target, restrict inspection-program comparability, split train/test
by time, and beat this rules-only baseline without future leakage.

With Comparison and Risk contracts now stable, the recommended next sprint is the Customer Report
Generator: reuse the two existing API results to create a Restaurant Health and Risk Profile first,
then add Competitor Comparison and Neighborhood Market Profile templates.
