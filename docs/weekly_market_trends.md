# Weekly multi-trend platform

> The three configured topics are now the **Monitoring** layer, not the market's
> complete trend universe. Topic-agnostic candidate discovery is documented in
> `docs/trend_discovery.md`. The original topic-query corpus must not be used as
> evidence of discovery recall.

## Delivered scope

The dashboard is now a static application shell backed by live Supabase REST data.
It refreshes every five minutes and does not require a Site rebuild when a new
weekly run is published.

Tracked definitions are config-driven:

- Matcha cafés;
- Omakase;
- Korean fried chicken.

The first completed-week run covers 2026-11-09 through 2026-11-15. Six public RSS
queries returned 141 documents. Deterministic topic rules accepted 69 documents
as traceable observations across the available historical result set. The
completed week and prior four weeks contained no eligible topic mentions, so all
three cards correctly report zero current mentions and insufficient history.
Older evidence is labeled historical context, not current momentum.

## Refresh

Manual production refresh:

```bash
make weekly-market-trends
make publish-weekly-market-trends
```

The first command fetches a new immutable source snapshot, applies exact
URL/content and title deduplication, extracts rule-backed observations, validates
cards, and writes `reports/weekly_market_trends.json`. The second publishes the
run, cards, evidence, and run marker in one transaction.

The prepared GitHub Actions workflow runs Monday at 11:00 UTC. It becomes active
only after this repository state is committed to the default branch and the
`SUPABASE_DB_URL` repository secret is configured. It is not represented as
active before those conditions are met.

## Dynamic serving

Four security-invoker views form the read-only browser contract:

- `market_trend_catalog_api`;
- `market_trend_latest_api`;
- `market_trend_history_api`;
- `market_trend_evidence_api`.

The frontend uses the project's publishable key. This key is intentionally public;
object grants, RLS, and policies enforce access. Browser roles have SELECT only on
the four views and no access to raw weekly runs or observations.

If REST is unavailable, the page displays the bundled validated weekly report as
an explicit offline snapshot. It never silently promotes the fallback to live
data.

## Rules and open-source model boundary

Rules always handle stable facts, dates, topic aliases, event labels, URLs, hashes,
and evidence spans. A local or controlled OpenAI-compatible open-source endpoint
may be configured with:

```text
OPEN_SOURCE_LLM_BASE_URL
OPEN_SOURCE_LLM_MODEL
```

The model is called only for rule-ambiguous events. Its JSON output is rejected
unless the event label is allowed, confidence is bounded, and the supporting span
appears verbatim in the source text. Model failure falls back to rules and records
`unavailable_safe_fallback`.

The first production run used `rules_only`; no model quality claim has been made.

## Remaining validity work

Weekly attention is now operational, but a trend requires repeated sampling.
Persistence remains disabled until at least 12 comparable completed snapshots
from the same sampling-frame ID and frame hash exist. The calculator now reads
persisted weekly metrics rather than assigning one completed week in code.
Topic-specific supply, longitudinal menu adoption, and independent consumer
demand are not yet present.

