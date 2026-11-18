# ADR 0006: Put topic-agnostic Discovery before known-topic Monitoring

- **Status:** Accepted for MVP
- **Date:** 2026-11-16
- **Validity review:** 2026-11-18

## Context

The existing weekly platform monitors three manually configured topics. Its 141
articles came from topic-bound search feeds, so the corpus can validate
Monitoring mechanics but cannot prove automatic discovery. It also previously
reported one completed snapshot week regardless of persisted history.

The product needs to find topics not already in a registry, avoid treating five
articles about one opening as five events, preserve sampling-frame changes, and
require human review before a candidate becomes a monitored topic.

## Decision

Keep the current Trend Explorer as the Monitoring layer and add a separate
Discovery layer before it.

Discovery uses general NYC restaurant feeds, deterministic relevance filters,
alias and context n-gram extraction, three separate deduplication stages, and
sampling-frame-specific weekly metrics. It produces a review ranking
(`Discovery Score`) and a validation measure (`Trend Confidence`) as separate
values. Only a reviewed candidate may be promoted into the known-topic registry.

Monitoring now reads real prior weekly rows from Supabase and compares only rows
from the same `sampling_frame_id` and frame hash. Missing weeks, frame changes,
incomplete sampling, or fewer than 12 comparable weeks block validation.

The read-only Dashboard adds Discover, Watchlist, and Validated Trends before the
existing Monitored Topics experience. Raw discovery tables remain backend-only;
only published candidate-card projections are browser-readable through
security-invoker views.

## Evidence for the decision

A real topic-agnostic run fetched 85 documents from five configured feeds. Four
feeds succeeded and one was unavailable, producing 0.80 sampling completeness.
Twenty-two documents passed NYC restaurant relevance. The run surfaced two
review candidates without a topic query:

- `Opening`: four completed-week events, three publishers, three source families,
  status `watching`, confidence 0.525;
- `Doughnut Shop`: one completed-week event plus historical context, status
  `new_candidate`, confidence 0.425.

Two dissimilar Voodoo Doughnut reports from Eater NY and What Now New York were
merged into one business event while retaining two publishers. Rules initially
misclassified `Bacio di Latte` as a dish, admitted a Hoboken item, and treated
“opening fire” as an opening event; brand connectors, geography checks, and
title/event gates removed those failures. This favored deterministic, inspectable
gates over an opaque end-to-end model for the MVP.

The blind fixture hides `ube latte` from the known registry and rediscovers it
from two restaurant-context documents. This proves the code path can discover an
unknown phrase, not that production discovery accuracy has reached its target.

The validity sprint added a 60-record manually reviewed, real general-corpus
benchmark. After correcting contextual event rules, event classification reached
0.95 accuracy. Strict DOHMH dictionary matching reached 1.00 precision and 0.67
recall; the misses were new or reopening entities absent from the license
registry. Exact-title duplicate recall was 0.02. The old TF-IDF threshold recalled
all same-event pairs but had 0.35 precision, while the old character-trigram
threshold had 0.91 recall and 0.44 precision. A grouped development/holdout
calibration selected TF-IDF at 0.40; the small 18-record holdout scored 1.00/1.00,
but full-sample hard negatives still showed guide/list false merges. TF-IDF is
therefore candidate recall for human review, not an automatic merge decision.

## Alternatives rejected or deferred

- **Treat topic-query feeds as discovery:** rejected because of selection bias.
- **Replace the current explorer:** rejected because its evidence-backed
  Monitoring contract is useful and already validated.
- **Publish a fixed number of trends:** rejected; zero or many candidates may
  pass the evidence gates.
- **Combine ranking and confidence:** rejected; novelty can rank high with weak
  history.
- **Pool Discovery and Monitoring histories:** rejected because their sampling
  frames have different denominators.
- **Automatically publish candidates:** rejected because cluster naming, generic
  event terms, aliases, and one-off events require review.
- **Embedding as a production dependency:** still deferred. The real benchmark
  does not yet demonstrate that a model is necessary; a future controlled spike
  must beat calibrated TF-IDF on a larger independent holdout.
- **Small LLM extraction:** deferred because no permitted local runtime is
  configured and no measured incremental gain exists. It may later resolve the
  four registry-missing entity cases, but cannot publish or validate a trend.
- **LLM trend declaration:** rejected. A future model may label clusters or
  resolve ambiguous extraction, but may not establish truth or opportunity.

## Consequences

The system can now surface candidate topics weekly without modifying the three
existing monitored topics. It is explainable and runs without paid APIs or a
model. It also accepts that the first weeks will mostly show `new_candidate`,
`watching`, or empty Validated Trends pages.

The main cost is operational: source-frame continuity and human review become
first-class product requirements. An editorial-attention trend remains an
attention trend, not consumer demand or a market gap.

## Re-evaluate when

- at least 12 comparable production weeks exist;
- a 50–100 item real general-corpus benchmark is labeled;
- duplicate-candidate recall is below 0.75 or Precision@10 is materially weak;
- a new embedding or small-model method improves recall/cluster purity without
  losing evidence spans or offline fallback;
- a source-family change requires a new sampling-frame version;
- a legal, stable search-intent, transaction, reservation, or menu-history source
  becomes available.

