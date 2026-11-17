# Customer Report Generator

Sprint 4 turns the existing Comparison and Inspection Risk contracts into client-readable reports.
It does not introduce a new analytical model or duplicate serving tables. Every report preserves the
source data version, displays missing values as unavailable, and states its interpretation limits.

## Report types

### Restaurant Health and Risk Profile

Select exactly one active restaurant. The report combines:

- latest grade, score, inspection date, and inspection recency;
- the seven-component explainable risk profile, band, and evidence confidence;
- up to five recent inspection events;
- up to five repeated violation patterns;
- NTA restaurant density, cuisine concentration, inspection benchmark, and outdoor dining context.

The risk score remains a current-state triage measure. It is not a prediction, compliance decision,
or statement of food safety.

### Competitor Comparison Report

Select two to four restaurants. This report reuses the existing `compare` action and shows the same
inspection, recurring-violation, outdoor dining, and neighborhood metrics side by side. Descriptive
leaders are calculated only within the selected set. The report does not claim causal advantage.

### Neighborhood Market Profile

Select one restaurant as a geographic anchor. The report reuses the one-restaurant profile response
to describe its matched NTA: population, active restaurant density, cuisine HHI, inspection context,
outdoor dining penetration, poverty, housing, education, and commute measures. Supply composition is
not treated as proof of demand or a market gap.

## HTTP contracts

The Health/Risk and Neighborhood reports call:

```text
GET /functions/v1/restaurant-comparison?action=profile&camis=<8-digit CAMIS>
```

`profile` requires exactly one unique eight-digit CAMIS and returns:

```text
dataVersion
restaurant
riskProfile
components[]
inspections[]
violationPatterns[]
```

The Edge Function assembles this response concurrently from the existing service-role-only views:

- `api_restaurant_comparison`
- `api_restaurant_risk_profile`
- `api_restaurant_inspection_history`
- `api_restaurant_violation_patterns`
- `api_data_version`

The Competitor report calls the existing contract:

```text
GET /functions/v1/restaurant-comparison?action=compare&camis=<2–4 CAMIS values>
```

No Supabase credential is embedded in the frontend. The public read-only Edge Function validates
inputs and uses its runtime service-role secret to access views that remain unavailable to browser
roles.

## HTML and PDF flow

Reports render as semantic HTML inside the existing responsive product. `Print / Save as PDF` applies
a Letter-size print stylesheet, hides application controls, preserves table headers and report colors,
and changes the document title to a stable filename based on report type, restaurant, and data date.
The browser print dialog performs the final PDF save; the server does not store customer reports.

## Interpretation and privacy boundaries

- Report prose is deterministic client-side formatting of returned metrics, not generative advice.
- Missing evidence stays missing and is never converted to zero or favorable performance.
- Inspection rates use inspection events, not source violation rows, as their denominator.
- Different inspection dates and programs can limit direct competitor comparisons.
- HHI and restaurant density describe supply composition; neither establishes unmet demand.
- ACS additive measures are aggregated to NTA geography. Invalid tract-median aggregation remains
  intentionally excluded.
- The reports contain public administrative restaurant data and are not persisted by the application.

## Verification

Automated tests cover report selection limits, deterministic summaries and filenames, profile API
validation, and all three report workflows at desktop and mobile viewports. Print CSS and a sample
Restaurant Health and Risk Profile PDF are visually inspected before release.
