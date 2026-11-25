# Customer Report Generator

Sprint 4 turns the existing Comparison and Inspection Risk contracts into client-readable reports.
Sprint 5 adds browser-only report customization without changing either backend contract.
It does not introduce a new analytical model or duplicate serving tables. Every report preserves the
source data version, displays missing values as unavailable, and states its interpretation limits.

## Report types

### Restaurant Health and Risk Profile

Select exactly one active restaurant. The report combines:

- latest grade, score, inspection date, and inspection recency;
- the explainable Risk Score v2 profile (four components: recent routine average, latest scored
  inspection, non-A grade share, recent repeat codes), band, and evidence confidence. See
  [risk_score_methodology.md](risk_score_methodology.md); the earlier seven-component v1 rule set
  is retired;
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

## Sprint 5 customization

Before selecting restaurants, an analyst can optionally add:

- a client name, displayed as `Prepared for …` in the report header;
- an analyst note, rendered as a dedicated report section with line breaks preserved;
- a report-type-specific section selection.

The Health/Risk Profile supports the executive summary, current snapshot, risk drivers, inspection
history, repeated violations, and neighborhood context. The Competitor report supports the executive
summary, inspection comparison, neighborhood comparison, and repeated violations. The Neighborhood
report supports the executive summary, market snapshot, demographic and commute context, anchor
restaurant context, and interpretation boundaries.

All sections are enabled by default. Choices are held separately for each report type, a restore
control returns the active type to its defaults, and generation requires at least one selected
section. Changing a customization invalidates an already rendered report so the visible report and
the eventual print/PDF always use the same inputs.

Client names are limited to 80 characters and analyst notes to 600 characters. Both are normalized
and inserted with DOM `textContent`; the application never treats either value as HTML. These values
remain in the current browser page only: they are not sent to the read-only Edge Function, written to
Supabase, placed in a URL, or restored after a page refresh.

## Interpretation and privacy boundaries

- Report prose is deterministic client-side formatting of returned metrics, not generative advice.
- Missing evidence stays missing and is never converted to zero or favorable performance.
- Inspection rates use inspection events, not source violation rows, as their denominator.
- Different inspection dates and programs can limit direct competitor comparisons.
- HHI and restaurant density describe supply composition; neither establishes unmet demand.
- ACS additive measures are aggregated to NTA geography. Invalid tract-median aggregation remains
  intentionally excluded.
- The reports contain public administrative restaurant data and are not persisted by the application.
- Client names and analyst notes may be private business information even though the underlying
  restaurant metrics are public. They must remain out of URLs, logs, and analytics payloads.

## Verification

Automated tests cover report selection limits, deterministic summaries and filenames, customization
normalization, empty-section prevention, selected-section rendering, profile API validation, and all
three report workflows at desktop and mobile viewports. Print CSS and a sample Restaurant Health and
Risk Profile PDF are visually inspected before release.
