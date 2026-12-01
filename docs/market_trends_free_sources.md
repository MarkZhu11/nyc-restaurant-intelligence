# Market Trends on free data (Stage 22)

Tool 04 answers "what is catching on in NYC food right now?" with free public sources only.
Code: `src/market_trend_board.py` (extract and build), `src/market_discovery.py` (Discover),
`config/market_trend_topics.json` (topics, thresholds, feeds, filters). Page:
`sites/market-trend-dashboard/trend/` (`index.html` tabs, `method.html` rules and sources).

## Data flow

1. `.github/workflows/market-trend-board.yml` runs every day at 11:00 UTC (and on pushes that
   change the board code). It runs `python -m src.market_trend_board --extract`.
2. Extract writes an immutable bundle under `data/market_board/raw/<date>/<run_id>/` with a
   SHA-256 per file: DOHMH openings, per-topic Google News, Wikipedia daily views, Discover
   headlines and the AI summary. Public-context sources (taxable sales, liquor licenses, City
   Record, Federal Register, optional Legistar) are extracted by `src.public_context`.
3. Build turns the bundle into `reports/market_trend_board.json`, checked by `validate_board`.
4. `python -m src.build_trend_dashboard` copies it into the static site, and the workflow commits
   both. The raw bundle is kept 30 days as a workflow artifact. Nothing is written to Supabase.

## Discover

- Headlines: four NYC food media RSS feeds plus about twenty broad Google News searches, each
  over the last 14 days and the 28 days before. News items count only if the title names an NYC
  place or the publisher is an NYC outlet (`nyc_filter`).
- Candidates: phrases ending in a food or format word ("dubai chocolate", "matcha bar") or a
  listed ingredient, seen in the last 2 weeks by at least 2 publishers.
- Measurement: articles in 2 weeks, this week, publishers, and the share of all headlines in the
  last 2 weeks divided by the share in the 4 weeks before. New = not seen before; growing =
  share ratio of 1.5 or more; ongoing otherwise. New DOHMH places in the last 8 weeks whose name
  contains the phrase are counted.
- AI summary: one call to GitHub Models (workflow `GITHUB_TOKEN`, `models: read`) or any
  OpenAI-compatible endpoint set with `LLM_BASE_URL`, `LLM_MODEL`, `LLM_API_KEY`. The model sees
  only the headlines and the measured phrases. A trend is kept only if its terms appear in at
  least two cited headlines; counts always come from the program. When the model is not
  available a template summary is used and the page says so.
- As of 2026-12-01 GitHub Models answers every request from this repository's workflow with
  `200 OK` and a plain-text body (checked with curl using the documented headers), so the board
  falls back to the template summary. To turn the AI summary on with another free provider, add
  repository variables `LLM_BASE_URL` and `LLM_MODEL` and the secret `LLM_API_KEY`
  (Settings > Secrets and variables > Actions). Any OpenAI-compatible `/chat/completions`
  endpoint works, for example a free Google AI Studio (Gemini) key with
  `LLM_BASE_URL=https://generativelanguage.googleapis.com/v1beta/openai`.

## Watchlist

| Signal | Compares | Up at | Down at | Minimum |
|---|---|---|---|---|
| New openings | Share of new NYC restaurants, last 12 months vs the 12 before | +15% | -13% | 20 places |
| News coverage | NYC Google News articles, last 2 weeks vs the 2 before, against the board median | +25% | -20% | 6 articles |
| Public interest | Wikipedia views, last 3 whole months vs a year earlier, against the board median | +15% | -13% | 3,000 views |

Rising needs at least two signals up and more up than down; cooling the reverse; otherwise
steady. The board median removes swings that hit every topic (Wikipedia traffic decline, news
index depth). Wikipedia is fetched daily and rolled up to whole months, because the monthly
endpoint returns a partial month at the edge of the range.

## Policy keywords

City Record rule notices and Federal Register documents (plus NYC Council matters with a free
Legistar token) are classified with the Stage 21 keyword dictionary. Tribal liquor ordinances,
WIC and school-meal programs, paperwork notices and federal-contractor wage notices are excluded
(`policy_exclude`). Counts are not legal advice.

## Tests

- `tests/test_market_trend_board.py`, `tests/test_market_discovery.py`: thresholds, verdicts,
  windows, NYC filter, AI validation, end-to-end build from a fake bundle.
- `web/tests/market-board.test.mjs`, `web/tests/palette.test.mjs`: page helpers, banned labels,
  palette contrast.
- `web/e2e/market-trends.spec.mjs`: the built site on desktop and phone width.
