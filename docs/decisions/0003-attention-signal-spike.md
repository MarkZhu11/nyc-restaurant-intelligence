# ADR 0003: Attention Signal Spike and Duplicate Candidate Method

- **Status:** Accepted for prototype; automatic event merge rejected
- **Date:** 2026-11-15
- **Scope:** Matcha café attention and official-menu presence in NYC

## Context

The supply MVP could describe Dining Out license issuance but could not support demand or market
opportunity conclusions. This sprint tested the first unstructured attention signal with 67 real,
manually reviewed RSS records and a live snapshot of 115 fetched entries / 114 unique documents. It
also captured four official menu pages as a second source.

## Decision

1. Use deterministic RSS/Atom parsing for source, title, URL, dates, hashes and short summaries.
2. Use explicit rules for event/status and a strict entity dictionary for high-precision extraction.
3. Require separate topic and NYC geography gates before a document becomes topic evidence.
4. Select character-trigram Jaccard at 0.20 for **duplicate candidate recall only**.
5. Do not automatically merge documents or count clusters as facts; precision was only 0.676.
6. Keep attention, search intent, menu adoption and consumer demand as different fields.
7. Keep `market_opportunity_status=insufficient_evidence` while consumer demand is unknown.
8. Capture official menu pages repeatedly; the first snapshot cannot measure adoption change.
9. Keep GDELT and YouTube optional. RSS/menu extraction must degrade safely without them.

## Evidence

| Method | Precision | Recall | F1 |
|---|---:|---:|---:|
| Exact normalized title | 1.000 | 0.030 | 0.059 |
| TF-IDF cosine | 0.375 | 0.818 | 0.514 |
| Character-trigram Jaccard | 0.676 | 0.758 | 0.714 |

The rule extractor reached event/status accuracy 1.000 and strict entity precision 1.000 on the 67
reviewed records. These are spike metrics, not a production SLA; the dictionary's unseen-entity
recall is not established.

The live run found a global search-feed false positive: an Atlanta Shogun Matcha opening. The NYC
geography gate excluded it. This failure demonstrates why query relevance alone cannot establish
market geography.

## Rejected or deferred

- **Exact title as the only duplicate method:** rejected due 0.030 recall.
- **TF-IDF as automatic clustering:** rejected due 0.375 precision at the recall-oriented threshold.
- **Character trigrams as automatic merge:** rejected despite best F1; false positives remain too
  frequent.
- **GDELT as a required source:** deferred after two HTTP 429 responses.
- **YouTube scraping:** rejected. Future use requires the official Data API, a key and quota review.
- **LLM extraction:** deferred. The deterministic spike met event/entity targets at zero model cost;
  no evidence yet shows an LLM would improve the hard duplicate cases enough to justify drift and
  reproducibility costs.
- **Menu adoption trend:** deferred until comparable historical snapshots exist.
- **Attention as demand:** rejected categorically; media mentions are not consumer behavior.

## Consequences

The system gains traceable unstructured observations and a reproducible review benchmark without a
paid API. It still cannot claim a Matcha trend or market opportunity from the current rolling feeds.
The user-facing card must surface the sample-frame limitation, excluded geography hits and unknown
demand.

## Re-evaluation triggers

- at least 90 days of daily/weekly comparable source snapshots;
- at least 100 additional cross-publisher labeled records;
- candidate precision below 0.80 remains operationally expensive after adding entity/date/location
  blocking;
- a permitted embedding or small LLM experiment demonstrates a material, reproducible lift over the
  char-trigram baseline;
- a real search-intent, reservation, transaction or foot-traffic source becomes available.
