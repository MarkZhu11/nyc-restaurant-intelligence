# Attention Signal Spike

## Scope and semantic contract

This spike tests whether free, traceable, non-transactional sources can produce a useful
`attention_momentum` input for a future two-sided Trend Card. It does **not** treat media mentions
as consumer demand.

The contract keeps these fields separate:

```json
{
  "attention_momentum": {"status": "insufficient_evidence", "value": null},
  "search_intent_momentum": null,
  "menu_adoption": {"status": "insufficient_history", "change": null},
  "consumer_demand": null,
  "market_opportunity_status": "insufficient_evidence"
}
```

## Sources actually run

On 2026-11-15 the extractor successfully fetched seven public feeds:

- Eater NY RSS/Atom;
- Gothamist RSS;
- What Now New York RSS;
- Secret NYC RSS;
- QSR Magazine RSS;
- What Now matcha search RSS;
- Secret NYC matcha search RSS.

The feeds returned 115 entries; URL/content identity reduced them to 114 unique normalized
documents. Each record keeps source, title, canonical URL, published/fetched timestamps, content
hash and a summary capped at 500 characters. Full article pages are not stored.

The secondary source is a first snapshot of four official pages:

- Matchaful cafés;
- 12 Matcha store/menu;
- Kettl locations, including Matcha Sen Mon Ten;
- Setsugekka official menu.

All four pages contained matcha offerings. This proves current presence only. With one snapshot,
`menu_adoption.change` remains null and status is `insufficient_history`.

GDELT DOC API returned HTTP 429 in two attempts and was not retried further. YouTube search was not
scraped; the official Data API requires a configured key and quota. Both adapters are non-required,
and the RSS/menu path runs without them.

Google News RSS was excluded after its feed notice restricted use to personal, non-commercial
purposes.

## Run and replay

Fetch a new snapshot:

```bash
.venv/bin/python -m src.attention_signals --extract
```

Replay the latest local snapshot without network access:

```bash
make attention-signals
```

Replay an explicit snapshot:

```bash
.venv/bin/python -m src.attention_signals \
  --snapshot-dir data/attention/raw/20261115T184909Z
```

Outputs:

- `reports/attention_signal_spike.json`;
- `reports/attention_dedup_benchmark.json`;
- ignored local metadata under `data/attention/raw/<snapshot_id>/`.

## Real benchmark

`tests/fixtures/attention_signals/real_rss_benchmark.json` contains 67 real RSS records manually
reviewed for:

- event type and planned/opened status;
- strict restaurant entity;
- neighborhood when explicitly named;
- matcha relevance;
- same-event duplicate cluster;
- evidence URL.

It includes exact repeats, paraphrased coverage of the same event, same brand/different event,
planned versus opened locations, menu launches, promotions, policy, ambiguous unnamed concepts and
unmatched entities.

Measured results:

| Metric | Result | Spike target |
|---|---:|---:|
| Event/status accuracy | 1.000 | >= 0.85 |
| Restaurant entity precision | 1.000 | >= 0.90 |
| Restaurant entity recall | 1.000 | diagnostic |
| Evidence traceability | 1.000 | 1.00 |
| Unsupported business conclusions | 0 | 0 |
| Unknown-demand safe fallback | 1.000 | 1.00 |

Duplicate candidate comparison on the same 33 labeled duplicate pairs:

| Method | Precision | Recall | F1 | Decision |
|---|---:|---:|---:|---|
| Exact normalized title | 1.000 | 0.030 | 0.059 | useful only for exact repeats |
| TF-IDF cosine, threshold 0.12 | 0.375 | 0.818 | 0.514 | high false-positive candidate volume |
| Character-trigram Jaccard, threshold 0.20 | 0.676 | 0.758 | 0.714 | selected for candidate recall only |

The selected method reaches the requested recall target but not automatic-merge precision. Its
false positives include unrelated NYC list articles and generic “to open new location” titles. Its
false negatives include FAA coverage with little lexical overlap and some updates to the same
Brooklyn building-collapse event. Therefore it may create review candidates, but it cannot merge
source documents or observations without a stricter event-key check or human confirmation.

Measured locally, the 67-record benchmark averaged 17.7 ms over 20 runs; a full offline replay of
the 114-document snapshot plus benchmark averaged 22.7 ms over 10 runs. These are development-machine
measurements, not production latency guarantees.

## Real Matcha result

After topic and NYC geography filtering:

- current 30-day eligible mentions: 0;
- prior 90-day mentions: 1;
- one Atlanta matcha result from the global What Now search feed was explicitly excluded;
- source diversity in the comparison window: 1;
- four official menu pages currently show matcha;
- no comparable menu history exists.

The raw mention diagnostic is not promoted to a momentum value because rolling RSS item limits do
not provide a stable sampling frame. The card therefore returns:

- `attention_momentum.status = insufficient_evidence`;
- `attention_momentum.value = null`;
- `metric_confidence = 0.20`;
- `business_inference_confidence = 0.10`;
- `consumer_demand = null`;
- `market_opportunity_status = insufficient_evidence`.

This is a verified negative result: the pipeline works and traces evidence, but the current sample
cannot support “Matcha attention is declining,” “demand is growing,” or “there is a market gap.”

## Refresh policy

- RSS metadata: daily or weekly snapshot; retain immutable manifests and hashes.
- Official menus: weekly is sufficient for the first 90-day adoption experiment.
- Re-estimate attention only after at least 90 days of comparable snapshots.
- Never backfill missing days from a current rolling RSS page as if it were complete history.
- Re-run the labeled benchmark whenever a source format, classifier rule or duplicate threshold
  changes.

## Known limits and next gate

- The 67 labels are title-level and intentionally strict; they are not a complete NYC news corpus.
- Dictionary entities have high precision but limited recall for unnamed or previously unseen
  restaurants.
- Summary matches receive lower extraction confidence than title matches.
- The current menu observation is presence, not dish-level item normalization.
- No transaction, reservation, search, foot-traffic or delivery-order source is connected.

Before promotion beyond prototype, collect 90 days of comparable snapshots, add a second permitted
attention source or search-intent series, and re-test duplicate clustering on at least 100 additional
cross-publisher records.
