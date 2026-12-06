// Signed-in download of the headlines behind the Market Trends page.
// Rows live in Supabase table public.trend_news_articles (RLS: authenticated only), filled
// daily by src/trend_news_store.py. Pure helpers here; the DOM wiring is in ../app.js.

export const NEWS_TABLE = "trend_news_articles";
export const NEWS_PAGE_SIZE = 1000; // Supabase's default PostgREST max-rows
export const NEWS_MAX_ROWS = 20000;
export const NEWS_PERIODS = [
  { days: 14, label: "Last 2 weeks" },
  { days: 30, label: "Last 30 days" },
  { days: 90, label: "Last 3 months" },
  { days: 365, label: "Last 12 months" },
];
export const NEWS_COLUMNS = [
  { key: "published_at", header: "published_at" },
  { key: "title", header: "title" },
  { key: "publisher", header: "publisher" },
  { key: "url", header: "url" },
  { key: "discover_topics", header: "discover_topics", value: (row) => (row.discover_topics || []).join("; ") },
  { key: "watch_topics", header: "watchlist_topics", value: (row) => (row.watch_topics || []).join("; ") },
];
const SELECT = "published_at,title,publisher,url,discover_topics,watch_topics";

export function sinceIso(days, now = new Date()) {
  const start = new Date(now.getTime() - Number(days) * 86_400_000);
  start.setUTCHours(0, 0, 0, 0);
  return start.toISOString();
}

// A PostgREST array literal element: quote it so commas, braces and spaces stay one value.
function arrayLiteral(value) {
  return `{"${String(value).replaceAll("\\", "\\\\").replaceAll('"', '\\"')}"}`;
}

export function newsQueryUrl(baseUrl, { days, topic = "", offset = 0, limit = NEWS_PAGE_SIZE, now } = {}) {
  const url = new URL(`/rest/v1/${NEWS_TABLE}`, baseUrl);
  url.searchParams.set("select", SELECT);
  url.searchParams.set("published_at", `gte.${sinceIso(days, now)}`);
  const tag = String(topic || "").trim();
  if (tag) {
    const literal = arrayLiteral(tag);
    url.searchParams.set("or", `(discover_topics.cs.${literal},watch_topics.cs.${literal})`);
  }
  url.searchParams.set("order", "published_at.desc,article_id.asc");
  url.searchParams.set("limit", String(limit));
  url.searchParams.set("offset", String(offset));
  return url.toString();
}

// Reads every page (up to NEWS_MAX_ROWS). fetchPage(url) resolves to an array of rows.
export async function fetchAllNews(fetchPage, baseUrl, options = {}) {
  const rows = [];
  for (let offset = 0; offset < NEWS_MAX_ROWS; offset += NEWS_PAGE_SIZE) {
    const page = await fetchPage(newsQueryUrl(baseUrl, { ...options, offset, limit: NEWS_PAGE_SIZE }));
    if (!Array.isArray(page)) throw new Error("Unexpected response");
    rows.push(...page);
    if (page.length < NEWS_PAGE_SIZE) return { rows, truncated: false };
  }
  return { rows, truncated: true };
}

export function newsFilename(days, topic, format, now = new Date()) {
  const day = now.toISOString().slice(0, 10);
  const slug = String(topic || "all-topics")
    .trim()
    .toLowerCase()
    .replace(/[^a-z0-9]+/g, "-")
    .replace(/^-+|-+$/g, "");
  return `nyc-food-news_${slug || "all-topics"}_${days}d_${day}.${format === "json" ? "json" : "csv"}`;
}

// Topic choices: Discover topic names and Watchlist topic ids, as stored in the table.
export function topicOptions(board) {
  const discover = (board?.discovery?.topics || []).map((row) => ({ value: row.name, label: row.name }));
  const watch = (board?.topics || []).map((row) => ({ value: row.id, label: row.label || row.id }));
  return { discover, watch };
}
