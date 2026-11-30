# KPI glossary

Definitions of the metrics that the tools and the analytics assistant report. Every metric is
computed from the latest published snapshot of the DOHMH inspection dataset (`43nn-pn8j`)
unless noted.

## Restaurant metrics

- **latest_scored_score / latest_scored_grade**: points and grade of the most recent inspection
  that received a score. Administrative, smoke-free and other unscored inspections are skipped.
- **recent_routine_mean_score**: average score of up to three latest routine initial
  inspections (cycle or pre-permit operational initial). Lower is better; 28 is the C line.
- **inspection_count**: all inspection records for the restaurant in the snapshot.
- **critical_inspection_rate**: share of inspections with at least one critical violation.
  About 86% of scored inspections have one, so this rate mostly reflects how often a
  restaurant was inspected and is shown as context, not scored.
- **historical_non_a_rate**: B or C grades divided by all A, B or C grades.
- **recent_repeated_code_count**: violation codes cited in at least two of the last three scored
  inspections.
- **days_since_last_inspection**: days between the latest inspection and the data-as-of date.
  The median gap between routine inspections is about 500 days, so a long gap is normal.

## Risk score (rules v2)

- **risk_score**: 0–100 triage score. Components: recent routine average (45 points), latest
  scored inspection (25), non-A grade share (20) and recently repeated violations (10). Missing
  components are dropped from the denominator.
- **risk_band**: Low below 25, Watch below 50, Elevated below 75, High at 75 or more. When the
  evidence is limited the band is `insufficient_evidence` and no band is shown.
- **evidence_confidence**: high (all four components and at least two routine inspections),
  moderate (at least 70 points of weight available and two scored inspections) or limited.
- **Back-tested band outcome**: share of restaurants whose next routine initial inspection
  scored 28 or more, by band: Low 6.3%, Watch 12.6%, Elevated 24.1%, High 35.3%
  (snapshot 2026-11-04, 14,717 restaurants).

## Neighborhood (2020 NTA) metrics

- **high_or_elevated_share**: share of rated restaurants in the NTA in the High or Elevated band.
- **median_risk_score**: median risk score of rated restaurants in the NTA.
- **expected_c_range_rate**: average of the back-tested band outcome rates over the NTA's rated
  restaurants, so the expected share whose next routine inspection lands in the C range.
  NTAs with fewer than 20 rated restaurants get no rank.
- **complaints_311_per_100_restaurants**: 311 food-establishment complaints in the last 365
  days per 100 mapped restaurants.
- **penetration (outdoor dining)**: share of the NTA's restaurants matched to a Dining Out NYC
  outdoor dining record; **penetration_index** divides it by the citywide share, and the tier
  compares a 95% Wilson interval with the city share (`insufficient_sample` below 30
  restaurants).
- **restaurants_per_1000**: restaurants per 1,000 residents (ACS 2024 population).
- **default_score / default_rank (neighborhood opportunity)**: weighted percentile score of the
  opportunity factors with the default weights; see the neighborhood opportunity docs.
- **cuisine gap shortfall**: expected minus observed restaurants of one cuisine, where expected
  comes from demographically similar NTAs. A gap means fewer restaurants than similar
  neighborhoods, not proven demand.
