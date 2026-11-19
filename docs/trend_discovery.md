# Trend Discovery and Monitoring

## Product contract

The Market Trend product now has two deliberately separate systems:

```text
general NYC restaurant sources
→ document relevance and document deduplication
→ candidate extraction and canonicalization
→ business-event deduplication
→ weekly candidate metrics
→ Discovery Score and review queue
→ human promotion
→ known-topic weekly monitoring
→ evidence-backed Trend Card
```

Discovery answers **what deserves investigation this week**. Monitoring answers
**how a reviewed topic changes across comparable weeks**. Neither system converts
editorial attention into consumer demand, and neither may declare a market
opportunity without a separate demand source.

## General sampling frame

`config/discovery_sources.json` defines
`nyc_restaurant_editorial_v1`. The sources are not bound to a topic or a search
query:

| Source | Family | Intrinsic scope |
|---|---|---|
| Eater NY general RSS | editorial news | NYC and restaurants |
| Gothamist general feed | local news | NYC only |
| What Now New York general feed | opening news | neither assumed |
| Secret NYC general feed | local lifestyle media | NYC only |
| QSR Magazine general feed | trade media | restaurants only |

Each source run records the expected sources, successful sources, status by
source, `sampling_frame_id`, frame hash, and sampling completeness. A topic is
never placed into the feed configuration. Adding or removing a source changes
the frame hash and prevents comparison with the old frame until enough new
history accumulates.

## Candidate extraction

The taxonomy in `config/topic_taxonomy.json` supports six candidate types:

- cuisine;
- dish or beverage;
- business format;
- menu or pricing format;
- business event;
- policy or cost.

Known aliases use deterministic matching. Unknown candidates use repeated
restaurant-context n-grams with stopword, location, and restaurant-brand
filters. At least two deduplicated documents are required to admit an unknown
candidate. The current implementation intentionally does not use an LLM to
announce or validate trends.

Three kinds of deduplication remain distinct:

1. document deduplication uses canonical URL, content hash, and exact title;
2. event deduplication uses event type, date proximity, character trigrams, and
   a shared restaurant/brand entity;
3. topic normalization uses canonical labels and aliases.

Multiple publishers covering one opening therefore produce publisher diversity
but one business event.

## Weekly metrics and history

Every admitted or already tracked candidate emits one row per completed week,
including zero-mention weeks. History reads are filtered by
`sampling_frame_id`; Discovery and known-topic Monitoring never pool their two
different sampling frames.

The weekly metric contains:

- mention, document, event, publisher, and source-family counts;
- geographic spread;
- optional menu-adoption and supply-event counts;
- duplicate concentration;
- sampling completeness;
- immutable document and event-cluster references.

`config/trend_thresholds.json` centrally defines a four-week current window, an
eight-week baseline, and a 12-consecutive-week validation minimum. Missing weeks,
an incomplete current window, or a changed frame block validation.

## Discovery Score versus Trend Confidence

Discovery Score is a 0–100 review ranking composed of burst, growth,
acceleration, source diversity, novelty, duplicate penalty, and sampling
penalty. It is not a probability, a trend score, or a business-opportunity
score.

Trend Confidence (shown in the dashboard as **Evidence coverage**) is separate.
It measures how much trustworthy evidence exists, not whether the trend is real:

```text
evidence_coverage = volume_factor × (0.30 history + 0.25 completeness
                    + 0.20 source diversity + 0.15 persistence
                    + 0.10 (1 − duplicate concentration))
volume_factor     = min(1, events in the current 4-week window / 4)
```

The volume factor was added on 2026-11-19: before it, a topic with a complete
12-week history and zero events scored 0.65. A candidate can rank highly in
Discovery while retaining low coverage.

Lifecycle states are:

```text
new_candidate → watching → emerging_candidate
              → validated_attention_trend → monitored_topic
```

Other terminal or diagnostic states are `rejected`, `merged`, `expired`,
`insufficient_history`, and `sampling_frame_changed`. A validated attention
trend currently requires:

- 12 consecutive comparable weeks;
- at least four distinct events in the current four-week window (a growth ratio
  on one or two events is noise);
- current four-week growth of at least 50% over the prior eight-week baseline;
- persistence of at least 0.75;
- at least two source families;
- duplicate concentration no greater than 0.60;
- sampling completeness of at least 0.80.

These are MVP thresholds and must be recalibrated after enough real history is
available.

### Historical general frame now verified

`config/discovery_history_sources.json` defines the separate,
topic-agnostic `google_news_nyc_restaurant_general_v1` frame. It uses two fixed
NYC restaurant/borough queries without a candidate name. The immutable bundle
`20261118T053731Z` covers 12 completed weeks from 2026-08-24 through 2026-11-15:

- 460 deduplicated real documents;
- 12 consecutive weeks and no missing week;
- 1.0 feed completeness in every week;
- one stable sampling-frame hash;
- 201 newly published candidate metrics/cards, including 129 explicit
  zero-mention rows in the validated bundle;
- all three known regression topics have 12 rows, including 12 zero weeks for
  Matcha and Korean fried chicken and 11 for Omakase.

The first GDELT attempt was stopped before publication after non-JSON responses,
rate limiting, and 0.5 completeness. The GDELT configuration remains an optional
experiment; it is not the evidence behind the published 12-week result.

## Human review

Discovery never publishes a candidate directly into Monitoring. The audited CLI
supports accept and monitor, reject, merge, rename, add alias, change entity
type, and mark as one-off event:

```bash
.venv/bin/python -m src.topic_promotion <candidate_id> accept_and_monitor \
  --reviewed-by "reviewer@example.com" \
  --reason "Canonical definition and evidence reviewed"
```

Actions are transactional and written to `trend_promotion_log`. Acceptance adds
or activates the corresponding known-topic definition. The owner-only Dashboard
shows the review queue but remains read-only; it does not expose review mutations
to a browser key.

## Run and refresh

```bash
make trend-discovery                 # fetch general feeds and build the report
make trend-dashboard                 # validate and bundle fallback artifacts
make trend-api                       # local read-only API on 127.0.0.1:8765
make publish-trend-discovery         # publish after schema authorization
make trend-discovery-benchmark       # evaluate the 60-record real benchmark
make audit-trend-discovery           # read-only production history/RLS audit
```

Local API routes include `/api/v1/discovery` and
`/api/v1/discovery/<candidate_id>`. The hosted Dashboard has Discover,
Watchlist, Validated Trends, and Monitored Topics pages. It refreshes every five
minutes. A live Supabase response is labeled as live; otherwise it labels and
uses the bundled manifest-validated snapshot.

The weekly GitHub Actions workflow runs Monitoring and Discovery on Monday at
11:00 UTC once it is on the default branch and `SUPABASE_DB_URL` is configured.
The source configuration says daily because collection may later run daily;
trend evaluation remains weekly.

## Database and access

Local migrations:

- `20261116213647_create_trend_discovery_platform.sql` creates backend-only
  candidates, aliases, mentions, event clusters, weekly metrics, evaluations,
  promotion logs, source runs, and candidate-card projections;
- `20261117022734_create_trend_discovery_serving.sql` exposes only two
  security-invoker, SELECT-only views for published cards.

Raw discovery tables have RLS enabled and no grants to `anon` or
`authenticated`. The private candidate-card projection has a SELECT policy only
for published rows. The two public views inherit that policy.

Both migrations were applied to production on 2026-11-18 after an exact remote
dry-run. The first general-feed run
`db2fb9f67bee76379e361d168c6344b8c04438644de6a616697195f80e07c038`
and the 12-week historical bundle were transactionally published. The owner-only
Dashboard can now read the security-invoker API rather than requiring its bundled
fallback.

The production audit confirms RLS on every private table, SELECT-only browser
access to published projections, `security_invoker=true` on both serving views,
and no missing historical week. Supabase's security advisor reports INFO-level
`rls_enabled_no_policy` notices on backend-only tables; this is the intended
deny-all posture, not a missing public policy. The performance advisor reports two
INFO-level missing covering indexes on optional promotion/merge foreign keys;
these do not affect current reads and are deferred to a separately authorized
migration.

One failed historical publication committed its first four weekly transactions
before the fifth week hit an application-level foreign-key bug. After the bug was
fixed, those four weeks received a second immutable source-run marker. The audit
therefore records 16 immutable run markers over 12 distinct weeks. Weekly metric
uniqueness prevents duplicate metric rows for the same candidate/week/frame/hash;
the markers are retained rather than deleting audit history.

## Verified capability and current limits

Verified now:

- topic-agnostic ingestion and repeatable document IDs;
- separate document, event, and topic deduplication;
- an unknown format rediscovered without a registry alias;
- zero-mention weekly metrics for tracked candidates;
- safe behavior for missing weeks, feed outages, and frame changes;
- separate ranking and confidence;
- evidence-linked candidate cards and read-only serving contracts;
- existing Monitoring explorer preserved behind Discovery.
- 12 real, consecutive general-frame weeks with explicit zero observations;
- a 60-record manually reviewed real general-corpus benchmark;
- event classification accuracy 0.95, strict dictionary entity precision 1.00
  and recall 0.67, and 100% evidence traceability;
- exact-title, TF-IDF, and character-trigram duplicate comparisons on the same
  sample. Calibrated TF-IDF at 0.40 is retained only for review-candidate recall.

Not yet established:

- unbiased production prevalence or Precision@10; the benchmark is deliberately
  duplicate-enriched and its 18-record grouped holdout is small;
- seasonal adjustment;
- menu adoption history for discovered topics;
- topic/NTA-level search intent, transaction, booking, or foot-traffic demand;
- fully browser-operated human review;
- causal explanation or autonomous market-opportunity decisions.

The source-access decision is documented in
`docs/market_demand_source_assessment.md`. Embeddings and a small LLM remain
deferred: no permitted local runtime is configured, and the current benchmark
does not demonstrate incremental out-of-sample value over calibrated TF-IDF plus
human review. Re-evaluate on a larger independent holdout, especially the
low-recall new-restaurant entity cases.

