# Two-sided Market Trend Card

## Delivered case

The first productized case is a planned **Matcha café** in NTA `MN0201`
(SoHo–Little Italy–Hudson Square), as of 2026-11-15. It combines evidence but
does not collapse unlike signals into a score:

- `supply_activity`: NTA-level Dining Out active-license issuance, all concepts;
- `attention_momentum`: NYC-wide Matcha media mentions from rolling RSS;
- `menu_adoption`: current presence on four official business/menu pages;
- `search_intent_momentum`: unknown;
- `consumer_demand`: unknown;
- `market_opportunity_status`: `insufficient_evidence`.

The card therefore says only that recent active-license issuance is below its
prior-period baseline. It cannot determine whether the café market is declining
or whether a gap exists. Recommendations are next investigations, not an opening
or investment verdict.

## Confidence contract

- `data_confidence`: source integrity, extraction, and matching.
- `metric_confidence`: whether the metric is stable for its stated scope/window.
- `business_inference_confidence`: whether the combined evidence supports a
  business conclusion. Unknown demand caps this at `0.25`; the current card is
  `0.10`.

The application validator and PostgreSQL constraint both enforce the unknown
demand gate. Every published card contains source URLs and limitations.

## Run locally

```bash
make market-trends
make attention-signals
make two-sided-trends
make trend-dashboard
make trend-api
```

Open `http://127.0.0.1:8765`. The read-only endpoints are `GET /health` and
`GET /api/v1/trends/two-sided`; all write methods return HTTP 405.

## Refresh and publish

Run the source pipelines, rebuild the card, review evidence and limitations, then:

```bash
./node_modules/.bin/supabase db push --remote --dry-run
make publish-market-trends
```

The publisher commits documents, observations, snapshots, evidence links, the
reviewed card, and a stable load marker in one transaction. An identical second
run is verification-only.
