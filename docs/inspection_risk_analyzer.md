# Inspection Risk Analyzer

> **Superseded scoring (2026-11-19):** the formula below is rules v1. The live definition is
> rules v2; see [risk_score_methodology.md](risk_score_methodology.md) for the components,
> back-test, and the v1 issues it fixes.

Sprint 3 adds an explainable, rules-based inspection triage profile to the same product surface as
the Restaurant Comparison Tool. It is a current-state summary for prioritizing review; it is not a
prediction of the next inspection, a compliance decision, or a statement of food safety.

## Product contract

The browser selects exactly one active restaurant and calls:

```text
GET /functions/v1/restaurant-comparison?action=risk&camis=<8-digit CAMIS>
```

The public Edge Function validates the identifier and reads service-role-only views using the
runtime secret. The browser never receives a service-role key. The response includes:

- the current core and enrichment data version;
- one restaurant risk profile and its evidence confidence;
- seven named rule components, points, maximum points, and availability;
- up to five repeated violation patterns.

The underlying `api_restaurant_risk_profile` view is `security_invoker`, revokes privileges from
`PUBLIC`, `anon`, and `authenticated`, and grants `SELECT` only to `service_role`.

## Rule set v1

Methodology version: `risk_rules_v1_2026_11`.

| Component | Weight | Rule |
|---|---:|---|
| Latest inspection score | 30 | 0–13 = 0; 14–27 = 15; 28+ = 30 |
| Recent score direction | 10 | 10 only when the two latest scored events use the same inspection program and the latest score is higher |
| Critical violation history | 20 | 0 / 7 / 13 / 20 points for 0 / 1 / 2 / 3+ critical inspection events |
| Repeated violation codes | 15 | 5 points per code observed in at least two distinct inspections, capped at three codes |
| Historical non-A share | 10 | B or C share among valid A/B/C grades, multiplied by 10 and rounded |
| Inspection recency gap | 5 | 0 through 180 days; 2 through 365 days; 5 above 365 days |
| Cuisine + NTA peer benchmark | 10 | 0 at or below peer rate; 5 within +10 percentage points; 10 above that; requires at least five other restaurants |

Inspection rates use inspection events as their denominator, not source violation rows. The peer
benchmark excludes the target CAMIS and uses other restaurants with the same cuisine description
and matched NTA in the same committed core/enrichment versions.

## Missing evidence and normalization

Unavailable components are removed from the available weight. They are not converted to zero risk.
The displayed score is:

```text
round(raw available points * 100 / available weight)
```

This keeps missing evidence visibly separate from favorable evidence. The API returns both
`raw_risk_points` and `available_weight`, and the UI shows unavailable components explicitly.

Evidence confidence is based only on available weight:

- High: 90–100
- Moderate: 70–89
- Limited: below 70

## Display bands

| Normalized score | Band |
|---:|---|
| 0–24 | Low |
| 25–49 | Watch |
| 50–74 | Elevated |
| 75–100 | High |

The labels are prioritization bands, not probabilities. The database sets `is_predictive = false`,
and the frontend repeats the non-predictive limitation beside every score.

## Verification

Automated coverage includes rule-language helpers, missing-value behavior, service-role isolation,
peer exclusion, weight normalization, Edge Function validation, and desktop/mobile workflows.
Live smoke tests cover a valid profile, multiple and malformed CAMIS rejection, Comparison API
regression, and CORS preflight.

The validated example CAMIS `50043922` produced 40 / 100, Watch band, High confidence on source data
dated 2026-10-30. Its raw component total was 40 from 100 available points. This example is evidence
that the implementation is internally consistent, not evidence that the rule set predicts future
outcomes.

## Limits and next model gate

Rule weights and thresholds are transparent product assumptions and have not been calibrated as
probabilities. Before a predictive second version, define a time-indexed target such as “critical
violation on the next routine inspection” or “next routine inspection does not receive A,” exclude
non-comparable inspection programs, split training and evaluation by time, and benchmark against the
rules-only baseline. No predictive label should be shown until that evaluation is complete.
