const numberFormatter = new Intl.NumberFormat("en-US", { maximumFractionDigits: 1 });
const integerFormatter = new Intl.NumberFormat("en-US", { maximumFractionDigits: 0 });
const dateFormatter = new Intl.DateTimeFormat("en-US", {
  month: "short",
  day: "numeric",
  year: "numeric",
  timeZone: "UTC",
});

export function hasValue(value) {
  return value !== null && value !== undefined && value !== "";
}

export function formatNumber(value, { integer = false, suffix = "" } = {}) {
  if (!hasValue(value) || !Number.isFinite(Number(value))) return "—";
  const formatter = integer ? integerFormatter : numberFormatter;
  return `${formatter.format(Number(value))}${suffix}`;
}

export function formatPercent(value, digits = 1) {
  if (!hasValue(value) || !Number.isFinite(Number(value))) return "—";
  return `${(Number(value) * 100).toFixed(digits)}%`;
}

export function formatDate(value) {
  if (!value) return "—";
  const date = new Date(`${value}T00:00:00Z`);
  return Number.isNaN(date.valueOf()) ? "—" : dateFormatter.format(date);
}

export function formatDays(value) {
  if (!hasValue(value) || !Number.isFinite(Number(value))) return "—";
  const days = Math.max(0, Math.round(Number(value)));
  if (days === 0) return "Today";
  if (days === 1) return "1 day";
  return `${integerFormatter.format(days)} days`;
}

export function formatOutdoorStatus(value) {
  if (value === "confirmed") return "Confirmed match";
  if (value === "needs_review") return "Match under review";
  return "No accepted match";
}

export function gradeTone(value) {
  if (value === "A") return "positive";
  if (value === "B") return "warning";
  if (value === "C") return "negative";
  return "neutral";
}

export function scoreTone(value) {
  if (!hasValue(value) || !Number.isFinite(Number(value))) return "neutral";
  const score = Number(value);
  if (score <= 13) return "positive";
  if (score <= 27) return "warning";
  return "negative";
}

export function groupBy(rows, key) {
  return rows.reduce((groups, row) => {
    const value = String(row[key] ?? "");
    const existing = groups.get(value) ?? [];
    existing.push(row);
    groups.set(value, existing);
    return groups;
  }, new Map());
}

/**
 * Shared y-domain for small-multiple score charts. Starting at zero and
 * reaching at least the C threshold keeps the A/B/C grade bands visible and
 * makes charts for different restaurants directly comparable.
 */
export function sharedScoreDomain(rows) {
  const scores = rows
    .filter((row) => hasValue(row.score) && Number.isFinite(Number(row.score)))
    .map((row) => Number(row.score));
  const top = scores.length ? Math.max(...scores) : 0;
  return { min: 0, max: Math.max(35, Math.ceil(top / 5) * 5 + 5) };
}

export function buildTrendGeometry(rows, width = 360, height = 190, padding = 34, domain = null) {
  const usable = rows
    .filter((row) => hasValue(row.score) && Number.isFinite(Number(row.score)))
    .map((row) => ({ ...row, score: Number(row.score) }));

  if (usable.length === 0) return { points: [], min: null, max: null };

  const scores = usable.map((row) => row.score);
  const rawMin = Math.min(...scores);
  const rawMax = Math.max(...scores);
  const min = domain ? domain.min : Math.max(0, Math.floor(rawMin / 5) * 5 - 5);
  const max = domain ? domain.max : Math.max(min + 10, Math.ceil(rawMax / 5) * 5 + 5);
  const xSpan = width - padding * 2;
  const ySpan = height - padding * 2;

  const points = usable.map((row, index) => {
    const x = usable.length === 1
      ? width / 2
      : padding + (index / (usable.length - 1)) * xSpan;
    const y = padding + ((max - row.score) / (max - min)) * ySpan;
    return { x, y, row };
  });

  return { points, min, max };
}
