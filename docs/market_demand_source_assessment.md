# Market demand and menu-history source assessment

Assessment date: 2026-11-18. This document distinguishes consumer-demand evidence
from attention, supply, and broad economic context. No source below is silently
relabelled as restaurant-level demand.

## Recommended source ladder

| Source | Signal and resolution | Access / legal posture | MVP decision |
|---|---|---|---|
| [NYC DCWP delivery-app aggregate tables](https://www.nyc.gov/site/dca/workers/Delivery-Worker-Public-Hearing-Minimum-Pay-Rate.page) | Quarterly NYC restaurant-delivery aggregate activity, Q1 2022–Q4 2025; a real transaction/delivery-demand proxy, but not cuisine, NTA, or restaurant level | Official NYC XLSX published from reports apps are required to submit | **Next free ingestion spike.** Keep as `citywide_delivery_transaction_context`, never topic demand. |
| [NYS taxable sales and purchases](https://data.ny.gov/d/ny73-2j3u) | Quarterly taxable sales by jurisdiction and NAICS industry from 2013; NYC-wide transaction/economic context | Official NY Open Data; preliminary periods can be revised and taxable sales are not identical to gross sales | **Next free ingestion spike.** Use quarterly restaurant-industry context and preserve preliminary/final status. |
| [Google Trends API alpha](https://developers.google.com/search/apis/trends) | Consistently scaled search interest, rolling five years, daily/weekly/monthly intervals and regional/subregional comparison | Official API but alpha access requires application | **Apply for access.** If approved, store as `search_intent_momentum`, not purchases. |
| [Google Ads keyword historical metrics](https://developers.google.com/google-ads/api/docs/keyword-planning/generate-historical-metrics) | Approximate monthly searches, up to four years, keyword close variants and geo targets | Official OAuth/API-access workflow; keyword planning has access-level restrictions and rate limits | **Conditional pilot after access approval.** Monthly cadence is too coarse for weekly trend cards but useful as a baseline. |
| [MenuStat researcher data/codebook](https://www.menustat.org/wp-content/uploads/public/variable-codebook-top-200.pdf) | Menu items for large chains, with stable menu-item IDs across years | Public research resource; chain/nutrition coverage is not representative of independent NYC restaurants | **Limited benchmark source.** Useful for longitudinal menu-method validation, not NYC-wide adoption. |
| [Common Crawl indexes](https://www.commoncrawl.org/get-started) | Repeated public captures of restaurant menu pages; monthly crawl partitions, free index/WARC access | Public web archive; coverage is incomplete. Follow rate guidance, retain minimal derived facts and source references, and review site/content rights before redistribution | **Controlled menu-history spike.** Query an allowlist of official restaurant domains; do not bulk scrape or store full pages. |
| [OpenTable partner APIs](https://docs.opentable.com/) | Availability, booking, and restaurant data depending on approved API | Requires partner application/approval; API data use and storage are contract-limited | **Not an MVP dependency.** Pursue only through a formal partnership and approved use case. |
| [Toast APIs](https://doc.toasttab.com/doc/devguide/devApiAccessRequirements.html) | Orders, checks, menu items, and payments for authorized restaurant locations | Requires an eligible restaurant subscription/employee authorization or formal integration partnership | **Opt-in customer connector only.** Never treat it as a public NYC market feed. |
| [YouTube Data API](https://developers.google.com/youtube/data/getting-started) | Video/creator mentions and engagement | Official API with project quota; it measures attention, not consumer demand | Keep as optional `attention_momentum`; do not populate `consumer_demand`. |

## Immediate implementation recommendation

1. Add the DCWP quarterly delivery tables and NYS taxable-sales series as broad
   NYC context. Their coarse geography and cadence must be visible on the card.
2. Apply for Google Trends alpha. If access is granted, run a fixed candidate
   dictionary with weekly New York regional observations and snapshot the query
   definition so comparisons remain reproducible.
3. Run a small MenuStat/Common Crawl experiment against an allowlist of chain and
   restaurant-owned menu URLs. Store item label, price if explicitly present,
   observed date, content hash, and evidence span—not the full page.
4. Treat OpenTable, Toast, and similar systems as permissioned connectors. Do not
   reverse-engineer consumer endpoints or scrape logged-in inventory.

## Product semantics

- Editorial/RSS/YouTube signals populate `attention_momentum`.
- Google Trends/Ads can populate `search_intent_momentum` after approved access.
- DCWP delivery and NYS taxable sales populate broad transaction context with
  their actual geography and cadence.
- Restaurant-authorized POS or reservation integrations may populate transaction
  or booking demand for that customer only.
- `consumer_demand` remains `unknown` for a cuisine/NTA trend unless a source at
  matching topic, geography, and time resolution supports it.

