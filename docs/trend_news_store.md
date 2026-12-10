# Trending news store and signed-in download

Mentor task (2026-12-06): keep the trending news in Supabase and let signed-in users download it.

## What is stored

`public.trend_news_articles` holds one row per headline that the daily Market trend board
fetched: Discover feeds and broad Google News searches (NYC items only, deduplicated by title
exactly as the Discover tab does) plus the Watchlist news searches.

| column | meaning |
|---|---|
| `article_id` | SHA-256 of the normalized title (the Discover tab's duplicate key) |
| `title`, `publisher`, `url`, `published_at` | from the RSS item; no article text is stored |
| `source_feed` | feed id, or `watchlist:<topic>` |
| `discover_topics` | Discover topic names whose match terms appear in the title (union over runs) |
| `watch_topics` | Watchlist topic ids whose news search returned it (union over runs) |
| `first_seen_run`, `last_seen_run`, `first_seen_at`, `last_seen_at` | board runs that saw it |

News is kept for a rolling 3 months (owner decision, 2026-12-06): every daily run deletes rows
published more than 90 days ago, so the table stays at a few MB. Change it with `--keep-days`
(minimum 14) or the `NEWS_KEEP_DAYS` repository variable.

## Who can do what

- **Signed-in users** (`authenticated` role, Supabase Auth from `web/lib/auth.mjs`) can `select`.
- **Anonymous visitors** (`anon`) get nothing: no grant and no policy.
- **Writes** go only through `public.ingest_trend_news(run_id, rows, keep_days)`, executable by
  `service_role` only. It upserts, merges topic tags and prunes old rows in one call.

## Daily write

`.github/workflows/market-trend-board.yml` runs `python -m src.trend_news_store` after the board
is committed. It needs the repository secret **`SUPABASE_SERVICE_ROLE_KEY`** (Supabase dashboard
→ Project Settings → API Keys → `service_role` / secret key). Optional repository variable
`SUPABASE_URL` overrides the project URL. Without the secret the step prints a dry-run summary
and the board still publishes. The step never fails the workflow.

Locally: `python -m src.trend_news_store --dry-run` (latest raw bundle under
`data/market_board/raw/`).

## Download

The Discover tab has a "Download the news behind these trends" panel. Signed-out visitors see a
Sign in link; signed-in users pick a period (2 weeks to 3 months), a topic and CSV or JSON. The
browser reads PostgREST with the user's access token, 1,000 rows per page, up to 20,000 rows.
CSV cells that start with `=`, `+`, `-` or `@` are prefixed with `'` (shared `lib/csv.mjs`).

## Space on the free plan (measured 2026-12-06)

The database was 465 MB of 500 MB. Only one restaurant snapshot (20261104T160158Z) is loaded;
`violations` (245 MB, of which 135 MB indexes) and `inspections` (61 MB) are most of it.
Space made for the news store:

- `sql/maintenance/2026-12-06_free_space_*.sql` (run once, after owner approval): delete the
  superseded enrichment 20261109T214341Z and empty the retired Stage 13–15 Market Trend tables.
  Preview first; the apply script refuses to run if the old enrichment is the latest one.
- Migration `20261206080000_merge_violation_key_indexes.sql`: one covering unique key instead of
  two indexes with the same columns (about 31 MB).

Loading the next restaurant snapshot would add about 400 MB next to the current one, so new
snapshots replace the old one instead: see [replace_snapshot.md](replace_snapshot.md).
