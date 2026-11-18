# Market Trend Discovery and Monitoring dashboard

This buildless, read-only dashboard adds Discovery in front of the existing
Trend Explorer. It requests Supabase serving views for ranked candidates and
monitored topics, then falls back to manifest-validated JSON artifacts.

From the repository root:

```bash
make two-sided-trends
make trend-discovery
make trend-dashboard
make trend-api
```

Open `http://127.0.0.1:8765`. Discover, Watchlist, and Validated Trends use the
general-feed candidate pipeline. Monitored Topics preserves the existing
two-sided explorer. Discovery Score is a review ranking, not a trend or
opportunity score; consumer demand remains unknown unless measured separately.
