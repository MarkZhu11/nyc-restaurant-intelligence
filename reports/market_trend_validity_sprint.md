# Market Trend Validity Sprint Report

**Run date:** 2026-11-15 (America/New_York)  
**Scope:** Trend Card semantic safety + real Attention Signal Spike  
**Remote changes:** none; both Market Trend migrations remain local only

## Outcome

The supply card now describes exactly what its evidence measures. The first unstructured attention
pipeline also runs end to end on real public sources, but correctly refuses to declare a Matcha
trend because its historical sampling frame is insufficient.

## 1. Supply-card semantic and safety corrections

Implemented contract changes:

- `declining` -> `license_supply_activity_declining`;
- `competition_pressure` -> `active_license_density_percentile`;
- split `confidence` into `data_confidence`, `metric_confidence`, and
  `business_inference_confidence`;
- unknown `demand_momentum` forces `market_opportunity_status=insufficient_evidence`;
- single official structured source may retain high data confidence, while business inference stays
  low;
- insufficient-evidence actions ask what to investigate next and do not recommend entering or
  avoiding a market.

The verified MN0201 result is:

```json
{
  "trend_stage": "license_supply_activity_declining",
  "market_opportunity_status": "insufficient_evidence",
  "demand_momentum": null,
  "supply_momentum": -0.388349,
  "active_license_density_percentile": 0.990991,
  "data_confidence": 0.999836,
  "metric_confidence": 0.75,
  "business_inference_confidence": 0.15
}
```

Interpretation: recent active-license issuance activity is below its prior-period baseline.
Consumer demand is unavailable, so the result cannot determine whether the overall restaurant
market is declining or whether a market gap exists.

## 2. Eight-NTA manual review

The review independently checked raw dated observations, 90-to-30-day normalization, rule boundary,
semantic scope, demand gating and recommendation safety. The machine-readable review is
`tests/fixtures/market_trends/nta_validity_review.json`.

| NTA | Current | Prior 90d | 30d baseline | Result | Review |
|---|---:|---:|---:|---|---|
| BK0201 Brooklyn Heights | 3 | 8 | 2.67 | supply stable | pass |
| BK1501 Gravesend East–Homecrest | 2 | 1 | 0.33 | insufficient evidence | pass |
| BX0701 University Heights North–Fordham | 1 | 0 | 0.00 | insufficient evidence | pass |
| MN0201 SoHo–Little Italy–Hudson Square | 5 | 68 | 22.67 | supply activity declining | pass |
| MN0203 West Village | 6 | 60 | 20.00 | supply activity declining | pass |
| MN0302 Lower East Side | 3 | 12 | 4.00 | supply activity saturating | pass |
| MN1202 Washington Heights North | 2 | 6 | 2.00 | supply stable | pass |
| QN0103 Astoria Central | 2 | 24 | 8.00 | supply activity saturating | pass with boundary note |

QN0103 is an important boundary case: growth is -75%, but persistence keeps the configured momentum
above the declining threshold. The stage is supply-scoped and is not promoted to a market claim.

## 3. Real Attention Signal Spike

Live extraction succeeded for all seven configured RSS feeds and four official menu pages:

- 115 fetched feed entries and 114 unique normalized documents;
- URL/date/hash/short-summary traceability;
- four current official menu confirmations;
- one cross-city Matcha hit excluded by the NYC geography gate;
- GDELT unavailable after two HTTP 429 attempts;
- YouTube not run because no API key was configured.

The 67-record real benchmark results are:

| Metric | Result | Target | Pass |
|---|---:|---:|---|
| Restaurant entity precision | 1.000 | >= 0.90 | yes |
| Event/status accuracy | 1.000 | >= 0.85 | yes |
| Best duplicate candidate recall | 0.758 | >= 0.75 | yes |
| Evidence traceability | 1.000 | 1.00 | yes |
| Unsupported business conclusions | 0 | 0 | yes |
| Unknown-demand safe fallback | 1.000 | 1.00 | yes |

Duplicate comparison:

| Method | Precision | Recall | F1 |
|---|---:|---:|---:|
| Exact normalized title | 1.000 | 0.030 | 0.059 |
| TF-IDF | 0.375 | 0.818 | 0.514 |
| Character-trigram Jaccard | 0.676 | 0.758 | 0.714 |

Character trigrams are selected only for review-candidate recall. Their precision is too low for
automatic event merge. Exact title remains a safe exact-repeat check; TF-IDF is not selected because
it produces nearly twice as many candidate pairs with lower F1.

Local timing on the current machine averaged 17.7 ms for the 67-record benchmark over 20 runs and
22.7 ms for a full hash-validated offline spike replay over 10 runs. All three methods have zero paid
API cost and require no model runtime.

## 4. Current Matcha output

After topic and NYC filtering, the real snapshot has zero current-30-day eligible mentions and one
prior-90-day mention. A current-vs-baseline diagnostic is calculated but not promoted to momentum,
because capped rolling RSS feeds are not a stable historical sampling frame.

The card returns:

- `attention_momentum.status=insufficient_evidence`;
- `attention_momentum.value=null`;
- `menu_adoption.status=insufficient_history`;
- `search_intent_momentum=null`;
- `consumer_demand=null`;
- `market_opportunity_status=insufficient_evidence`;
- metric confidence 0.20 and business-inference confidence 0.10.

Recommended actions are data-collection tasks: accumulate comparable snapshots, add a permitted
behavioral demand series, and capture menu pages repeatedly.

## 5. Verified versus prototype

Actually run and verified:

- revised supply card and local DuckDB persistence;
- eight-NTA raw/count/stage safety review;
- public RSS/Atom ingestion with source hashes;
- 67-record manual benchmark and three dedup methods;
- official menu-page presence snapshot;
- topic plus NYC geography gating;
- offline snapshot replay;
- safe fallback with GDELT/YouTube unavailable;
- unknown demand and insufficient history gating.

Still prototype or not implemented:

- stable 90-day attention time series;
- menu adoption change;
- search intent or consumer demand;
- automatic duplicate/event merge;
- general unseen-restaurant entity recall;
- remote Supabase publication, API and dashboard;
- LLM or embedding comparison on the real benchmark.

The LLM/embedding branch was not forced: deterministic extraction met event/entity targets, while the
remaining duplicate errors require event-level semantics and more cross-publisher labels. Re-evaluate
only with an approved local/paid model setup and a measured lift over the char-trigram baseline.

## 6. Reproduction

```bash
make market-trends
make attention-signals
.venv/bin/python -m pytest tests/test_market_trends.py tests/test_attention_signals.py -q
make verify
```

Fetch a new public snapshot only when network access is intended:

```bash
.venv/bin/python -m src.attention_signals --extract
```

The pre-validity derived DuckDB was preserved at
`/private/tmp/market_trends_pre_validity_20261115.duckdb`; the default derived database was rebuilt
under the corrected contract.
