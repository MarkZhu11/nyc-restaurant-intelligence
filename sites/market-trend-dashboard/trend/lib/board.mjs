// Pure helpers for the Market Trends page. Kept free of the DOM so node --test can cover them.

const MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];

export const VERDICT_LABEL = { rising: "Rising", steady: "Steady", cooling: "Cooling" };
export const STATUS_ARROW = { up: "▲", flat: "●", down: "▼" };

// "2026-11-22" or an ISO timestamp -> "Nov 22, 2026"; parsed by hand so time zones cannot shift it.
export function readableDate(value) {
  const match = /^(\d{4})-(\d{2})(?:-(\d{2}))?/.exec(String(value ?? ""));
  if (!match) return "";
  const month = MONTHS[Number(match[2]) - 1];
  return match[3] ? `${month} ${Number(match[3])}, ${match[1]}` : `${month} ${match[1]}`;
}

export function shortMonth(value) {
  const match = /^(\d{4})-(\d{2})/.exec(String(value ?? ""));
  return match ? `${MONTHS[Number(match[2]) - 1]} ${match[1].slice(2)}` : "";
}

// A ratio of 1.42 reads as "+42%"; null stays a dash.
export function changeLabel(ratio) {
  if (ratio == null || !Number.isFinite(Number(ratio))) return "—";
  const percent = Math.round((Number(ratio) - 1) * 100);
  return `${percent > 0 ? "+" : ""}${percent}%`;
}

export function compactMoney(value) {
  if (value == null || !Number.isFinite(Number(value))) return "—";
  const number = Number(value);
  if (Math.abs(number) >= 1e9) return `$${(number / 1e9).toFixed(2)}B`;
  if (Math.abs(number) >= 1e6) return `$${(number / 1e6).toFixed(1)}M`;
  return `$${Math.round(number).toLocaleString("en-US")}`;
}

export function signedPercent(fraction) {
  if (fraction == null || !Number.isFinite(Number(fraction))) return "—";
  const percent = Math.round(Number(fraction) * 1000) / 10;
  return `${percent > 0 ? "+" : ""}${percent}%`;
}

export function filterTopics(topics, { verdict = "all", kind = "all" } = {}) {
  return (topics || []).filter(
    (topic) => (verdict === "all" || topic.verdict === verdict) && (kind === "all" || topic.kind === kind),
  );
}

// One sentence a reader can check: which signals moved and by how much.
export function verdictReason(topic) {
  const names = { supply: "new openings", news: "news coverage", interest: "public interest" };
  const parts = [];
  for (const key of ["supply", "news", "interest"]) {
    const signal = topic.signals?.[key];
    if (!signal || signal.status == null) continue;
    const direction = { up: "up", flat: "flat", down: "down" }[signal.status];
    parts.push(`${names[key]} ${direction} (${changeLabel(signal.value)})`);
  }
  return parts.join(", ");
}

// News and interest are shown relative to the typical topic, so the raw counts and the
// board's typical change are both spelled out for the reader to check the arithmetic.
export function signalDetail(key, signal) {
  if (!signal) return "Not tracked for this topic";
  let text = "";
  if (key === "supply") text = `${signal.recent_count} new places vs ${signal.prior_count} a year before`;
  if (key === "news") {
    const weeks = Math.round((signal.window_days ?? 42) / 7);
    text = `${signal.recent_count}${signal.capped ? "+" : ""} articles vs ${signal.prior_count} in the ${weeks} weeks before`;
    if (signal.week_count != null) text += `; ${signal.week_count} this week`;
  }
  if (key === "interest") text = `${Math.round(signal.recent_views / 1000)}k views vs ${Math.round(signal.prior_views / 1000)}k a year earlier`;
  return text;
}

// Discover tab -------------------------------------------------------------

export const DISCOVERY_LABEL = { new: "New", growing: "Growing", ongoing: "Ongoing" };

// "+120% share of headlines vs the 4 weeks before", or that it was not seen before.
export function discoveryChange(row) {
  if (!row.articles_baseline) return "Not in the 4 weeks before";
  if (row.growth == null) return "";
  return `${changeLabel(row.growth)} share of headlines vs the 4 weeks before`;
}

export function discoveryCounts(row) {
  const publishers = row.publishers?.length ?? 0;
  return `${row.articles_2w} articles in 2 weeks · ${row.articles_week} this week · ${publishers} ${publishers === 1 ? "publisher" : "publishers"}`;
}

export function filterDiscovery(rows, status = "all") {
  return (rows || []).filter((row) => status === "all" || row.status === status);
}

// "1 up · 0 down", plus which way a steady topic leans when one source has moved.
export function verdictNote(topic) {
  const ups = topic.signals_up ?? 0;
  const downs = topic.signals_down ?? 0;
  const lean = topic.verdict === "steady" && ups !== downs ? (ups > downs ? " · leaning up" : " · leaning down") : "";
  return `${ups} up · ${downs} down${lean}`;
}

export function verdictCounts(topics) {
  const counts = { rising: 0, steady: 0, cooling: 0 };
  for (const topic of topics || []) counts[topic.verdict] = (counts[topic.verdict] || 0) + 1;
  return counts;
}

export function safeLink(url) {
  try {
    const parsed = new URL(url);
    return ["http:", "https:"].includes(parsed.protocol) ? parsed.href : null;
  } catch {
    return null;
  }
}

// Bars for a small inline SVG chart: heights scaled to the series maximum, never below zero.
export function barGeometry(values, { width = 240, height = 56, gap = 2 } = {}) {
  const numbers = values.map((value) => (Number.isFinite(Number(value)) ? Math.max(0, Number(value)) : null));
  const max = Math.max(1, ...numbers.filter((value) => value != null));
  const step = values.length ? width / values.length : width;
  return numbers.map((value, index) => {
    const h = value == null ? 0 : Math.max(value > 0 ? 1.5 : 0, (value / max) * height);
    return { x: index * step + gap / 2, y: height - h, width: Math.max(1, step - gap), height: h, value };
  });
}
