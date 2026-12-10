# Restaurant Intelligence unified site

This buildless static site combines the public-dataset restaurant tools and the
non-dataset Market Trend workflow behind one Restaurant Intelligence home page.
The deployable bundle contains:

- `/` — unified tool catalog;
- `/tools/restaurant/` — comparison, risk and report tools;
- `/tools/market-trends/` — discovery and monitored trends.

Source is split by responsibility: `portal/` contains the shared entry,
`trend/` contains the Market Trend application, and the
repository-level `web/` directory contains the operational restaurant tools.
`dist/` is generated and committed because OpenAI Sites deploys it directly.

From the repository root:

```bash
make two-sided-trends
make trend-discovery
make trend-dashboard
make trend-api
```

Open `http://127.0.0.1:8765`. The build validates and copies the trend artifacts,
then assembles all four tools into `dist/`. Restaurant operations are served by
the `restaurant-comparison` Edge Function. Market Trend first queries read-only
Supabase views and explicitly reports when it falls back to manifest-validated
JSON snapshots. Discovery Score remains a review ranking, not a trend or
opportunity score; consumer demand remains unknown unless measured separately.

Maps and charts: `web/map.js` (Leaflet 1.9.4, bundled under `web/vendor/leaflet/`,
on OpenStreetMap tiles, muted in viz.css) draws the simplified 2020 NTA outlines in
`web/data/nta2020.json` (`make nta-boundaries`), and `web/charts.js` holds the
small SVG/HTML charts. Market Trends loads both from `../restaurant/`, so the
two tools must be deployed side by side as they are in `dist/`. Pins for lists
(risk triage, outdoor candidates) use the Edge Function's `locations` action.

The existing `.openai/hosting.json` project ID and access settings are preserved
so updates deploy to the same URL.
