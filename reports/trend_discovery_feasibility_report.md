# Trend Discovery Feasibility Report

**Run date:** 2026-11-16 (America/New_York)  
**Completed week:** 2026-11-09 through 2026-11-15  
**Sampling frame:** `nyc_restaurant_editorial_v1`

> 2026-11-18 validity update: the original one-week spike below remains the
> Discovery design baseline. Production publication, 12-week historical
> validation, and the real general-corpus benchmark are now complete; their
> results are recorded in the later sections of this report.

## Question

Can the platform discover review-worthy NYC restaurant topics from general
sources, instead of selecting a topic first and then searching for it, while
remaining explainable and safe under sparse history?

## Real spike

The run used five public general RSS feeds with no `trend_id` and no topic query.
Results:

| Measure | Result |
|---|---:|
| Fetched documents | 85 |
| NYC restaurant-eligible documents | 22 |
| Successful feeds | 4 / 5 |
| Sampling completeness | 0.80 |
| Admitted candidates | 2 |
| Validated attention trends | 0 |

Secret NYC was unavailable. The run retained that failure and applied a sampling
penalty; it did not manufacture a decline.

### Candidate results

| Candidate | Type | Current documents | Events | Publishers | Families | Discovery Score | Trend Confidence | Status |
|---|---|---:|---:|---:|---:|---:|---:|---|
| Opening | business event | 4 | 4 | 3 | 3 | 69.0 | 0.525 | watching |
| Doughnut Shop | business format | 1 | 1 | 1 | 1 | 42.3333 | 0.425 | new candidate |

Both failed the `requires_12_consecutive_weeks` gate. Growth, acceleration, and
persistence remained null because there is no comparable baseline. Neither was
represented as a consumer-demand trend or market opportunity.

The `Opening` candidate also exposes an important product issue: a generic event
type may be useful as a market-activity facet but is not automatically a useful
topic definition. It remains in the human review queue, where it can be rejected,
renamed, or replaced by narrower promoted topics.

## Deduplication observations

Document, event, and topic deduplication were evaluated separately.

- Exact URL/content/title matching prevents identical documents from multiplying.
- Eater NY and What Now New York used dissimilar headlines for the same Voodoo
  Doughnut opening. Shared entity plus event/date evidence merged them into one
  event and preserved two publishers.
- Two Bacio di Latte reports also formed one opening event.
- Publisher diversity therefore measures independent coverage while event count
  measures distinct business events.

## Failure-driven rule changes

| Failure | Observed risk | Change |
|---|---|---|
| Hoboken article entered a nominal NY feed | false NYC geography | explicit NYC-term requirement for non-intrinsic feeds |
| Toys “R” Us item entered an opening feed | non-restaurant candidate | restaurant-context requirement |
| “opening fire” looked like an opening | lexical false event | event aliases restricted to title plus event classifier |
| Bacio di Latte looked like a dish | restaurant brand became phrase candidate | brand-connector filtering for unknown dish phrases |
| Dissimilar Voodoo headlines did not cluster on title alone | duplicate-event leakage | shared brand entity plus character-trigram evidence |

These errors were easier to diagnose and repair with deterministic evidence
spans than with an end-to-end model.

## Blind discovery check

The regression test removes `ube latte` from the registry, supplies two different
restaurant-context documents, and verifies that the n-gram path produces one
`dish_beverage` candidate with two traceable mentions. The real general run also
surfaced `Doughnut Shop`, which was not one of the three monitored topics.

The validity sprint subsequently added 60 real records from the topic-agnostic
historical corpus. The fixture is manually labeled for event type, strict
restaurant entity, same-event clusters, and source URL. It is deliberately
duplicate-enriched and therefore does not estimate market prevalence or
Precision@10.

| Method/metric | Result |
|---|---:|
| Event classification after failure-driven rule revision | 0.95 accuracy |
| DOHMH restaurant dictionary | 1.00 precision / 0.67 recall |
| Exact-title event dedup | 1.00 precision / 0.02 recall |
| TF-IDF, legacy 0.12 threshold | 0.35 precision / 1.00 recall |
| Character trigrams, legacy 0.20 threshold | 0.44 precision / 0.91 recall |
| TF-IDF, development-selected 0.40 threshold | 0.76 precision / 0.74 recall on development |
| TF-IDF, grouped 18-record holdout | 1.00 precision / 1.00 recall |
| Evidence traceability | 1.00 |
| Unsupported business conclusions | 0 |

The grouped holdout is too small to prove production quality. Calibrated TF-IDF
is retained only to generate human-review candidates; it may not automatically
merge events. The remaining entity misses are new/reopening restaurants absent
from the inspection registry, which identifies the next controlled candidate-
recall experiment.

## Trend evaluation comparison

The transparent gate approach and the statistical window approach are both kept,
but serve different roles:

| Method | Current value | Limitation |
|---|---|---|
| Discovery Score | ranks new/bursty candidates despite short history | high rank is not validation |
| 4-week vs 8-week baseline | supplies growth and persistence once 12 weeks exist | cannot run honestly in week one |
| sampling-frame gate | prevents source additions/outages from becoming trends | resets comparable history after frame changes |
| duplicate concentration | penalizes a single event amplified by many documents | event clustering errors affect the penalty |

Synthetic boundary tests confirm that 12 comparable weeks can validate a trend,
while a missing week, frame change, or incomplete current window blocks it.

## Architecture result

The selected MVP is deterministic and hybrid, without a mandatory model:

- rules and source metadata for stable facts and relevance;
- aliases plus restaurant-context n-grams for candidate extraction;
- character trigrams plus shared entity for event deduplication;
- Python/SQL weekly metrics for ranking and validation;
- human review for canonical definition and promotion;
- the existing known-topic engine for continuing Monitoring.

Embedding remains a candidate-recall experiment, not a production dependency.
The real benchmark did not establish incremental need over calibrated TF-IDF,
and no embedding runtime is installed. Small-LLM extraction is also deferred:
no permitted local runtime is configured and no measured gain exists. Any future
model must beat the lightweight baseline on a larger independent holdout, retain
verbatim evidence spans, and preserve the offline deterministic fallback.

## Verification completed

- real public-feed run: 85 documents, 22 eligible, 2 candidates;
- repeated IDs and hash-validated report;
- document, event, and topic dedup tests;
- unknown-candidate blind test;
- 12-week, missing-week, frame-change, and feed-outage tests;
- zero-mention metric test;
- security-invoker and SELECT-only serving migration tests;
- read-only local Discovery API and four-page Dashboard regression;
- production-target Supabase migration dry-run;
- owner-only Dashboard deployment with an explicitly labeled validated fallback.
- production application of both Discovery migrations after an exact dry-run;
- first immutable general-feed run and 12 immutable historical weekly runs;
- 460 historical documents across 12 consecutive weeks with 1.0 completeness;
- 201 newly published historical metrics/cards, including 129 zero rows;
- 60-record real general-corpus benchmark and grouped holdout comparison;
- post-publication RLS, grants, security-invoker views, and advisor audit.

## Production release and audit

The two Discovery migrations were applied on 2026-11-18. The first live run ID
is `db2fb9f67bee76379e361d168c6344b8c04438644de6a616697195f80e07c038`.
The historical frame spans 2026-08-24 through 2026-11-15 with no missing week and
one frame hash. All backend tables have RLS. Browser roles can SELECT only the
published projections and the two public views have `security_invoker=true`.

An initial history publication committed four weekly transactions before a
fifth-week foreign-key failure. The repaired replay retained those immutable
markers and published a complete set, so production has 16 source-run markers
over 12 distinct weeks; four weeks have an earlier and a repaired run marker.
Candidate/week/frame/hash uniqueness prevents duplicate metric rows. This event
is retained in the audit rather than hidden by destructive cleanup.

Supabase security advisors show INFO-only `RLS Enabled No Policy` notices for the
intentionally backend-only deny-all tables. Performance advisors show two
INFO-only missing optional foreign-key indexes; they are deferred to a future
forward migration rather than changing the authorized two-migration scope.

## Next three validity steps

1. Integrate the official NYC DCWP delivery-app aggregates and NYS quarterly
   taxable-sales series as explicitly coarse citywide transaction context.
2. Expand the general-corpus benchmark with a genuinely independent later-period
   holdout and measure Precision@10, false-burst rate, and topic stability.
3. Apply for Google Trends alpha/Google Ads keyword access and run a controlled
   menu-history spike using MenuStat or allowlisted Common Crawl captures before
   reconsidering embeddings or a small LLM.

