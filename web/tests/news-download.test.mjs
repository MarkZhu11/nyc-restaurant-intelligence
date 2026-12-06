import assert from "node:assert/strict";
import { test } from "node:test";

const news = await import(new URL("../../sites/market-trend-dashboard/trend/lib/news-download.mjs", import.meta.url));
const NOW = new Date("2026-12-06T15:30:00Z");

test("query reads the signed-in table with a date floor and stable order", () => {
  const url = new URL(news.newsQueryUrl("https://p.supabase.co", { days: 14, now: NOW }));
  assert.equal(url.pathname, "/rest/v1/trend_news_articles");
  assert.equal(url.searchParams.get("published_at"), "gte.2026-11-22T00:00:00.000Z");
  assert.equal(url.searchParams.get("order"), "published_at.desc,article_id.asc");
  assert.equal(url.searchParams.get("limit"), "1000");
  assert.equal(url.searchParams.get("or"), null);
});

test("a topic filter matches either tag array and is quoted", () => {
  const url = new URL(news.newsQueryUrl("https://p.supabase.co", { days: 30, topic: 'dubai "x", chocolate', now: NOW }));
  assert.equal(
    url.searchParams.get("or"),
    '(discover_topics.cs.{"dubai \\"x\\", chocolate"},watch_topics.cs.{"dubai \\"x\\", chocolate"})',
  );
});

test("fetchAllNews pages until a short page", async () => {
  const seen = [];
  const full = Array.from({ length: news.NEWS_PAGE_SIZE }, (_, i) => ({ title: `t${i}` }));
  const result = await news.fetchAllNews(
    async (url) => {
      seen.push(new URL(url).searchParams.get("offset"));
      return seen.length === 1 ? full : [{ title: "last" }];
    },
    "https://p.supabase.co",
    { days: 14, now: NOW },
  );
  assert.deepEqual(seen, ["0", "1000"]);
  assert.equal(result.rows.length, 1001);
  assert.equal(result.truncated, false);
});

test("fetchAllNews rejects a non-array response", async () => {
  await assert.rejects(news.fetchAllNews(async () => ({ message: "JWT expired" }), "https://p.supabase.co", { days: 14 }));
});

test("filename names topic, period, day and format", () => {
  assert.equal(news.newsFilename(14, "", "csv", NOW), "nyc-food-news_all-topics_14d_2026-12-06.csv");
  assert.equal(news.newsFilename(90, "Dubai Chocolate!", "json", NOW), "nyc-food-news_dubai-chocolate_90d_2026-12-06.json");
});

test("topic options come from Discover names and Watchlist ids", () => {
  const options = news.topicOptions({ discovery: { topics: [{ name: "matcha" }] }, topics: [{ id: "thai", label: "Thai" }] });
  assert.deepEqual(options, { discover: [{ value: "matcha", label: "matcha" }], watch: [{ value: "thai", label: "Thai" }] });
});
