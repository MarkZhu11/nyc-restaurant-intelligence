// Human-readable data dates: "Oct 30, 2026 · 30 days ago" instead of raw snapshot IDs.
// Pure functions; "today" is passed in so tests and screenshots are deterministic.

import { formatDate } from "./metrics.mjs";

const DAY_MS = 24 * 60 * 60 * 1000;

function utcDay(value) {
  if (value instanceof Date) {
    return Date.UTC(value.getFullYear(), value.getMonth(), value.getDate());
  }
  const match = /^(\d{4})-(\d{2})-(\d{2})/.exec(String(value ?? ""));
  return match ? Date.UTC(Number(match[1]), Number(match[2]) - 1, Number(match[3])) : null;
}

// "20261104T160158Z" -> "2026-11-04"
export function snapshotIsoDate(snapshotId) {
  const match = /^(\d{4})(\d{2})(\d{2})T/.exec(String(snapshotId ?? ""));
  return match ? `${match[1]}-${match[2]}-${match[3]}` : null;
}

// "20261104T160158Z" -> "Nov 4, 2026"
export function formatSnapshotDate(snapshotId) {
  const iso = snapshotIsoDate(snapshotId);
  return iso ? formatDate(iso) : "—";
}

export function daysOld(isoDate, today = new Date()) {
  const then = utcDay(isoDate);
  const now = utcDay(today);
  if (then == null || now == null) return null;
  return Math.max(0, Math.round((now - then) / DAY_MS));
}

export function formatAge(days) {
  if (days == null) return "";
  if (days === 0) return "today";
  if (days === 1) return "yesterday";
  if (days < 14) return `${days} days ago`;
  if (days < 60) return `${Math.round(days / 7)} weeks ago`;
  const months = Math.round(days / 30.44);
  return months < 24 ? `${months} months ago` : `${Math.round(days / 365.25)} years ago`;
}

// DOHMH refreshes the inspection dataset daily; we publish a snapshot roughly monthly.
export function freshnessLevel(days) {
  if (days == null) return "unknown";
  if (days <= 35) return "current";
  if (days <= 75) return "aging";
  return "stale";
}

export function freshnessSummary(version, today = new Date()) {
  if (!version) return null;
  const days = daysOld(version.data_as_of_date, today);
  const age = formatAge(days);
  return {
    dataAsOf: formatDate(version.data_as_of_date),
    age,
    level: freshnessLevel(days),
    dataAsOfText: age ? `${formatDate(version.data_as_of_date)} · ${age}` : formatDate(version.data_as_of_date),
    update: formatSnapshotDate(version.snapshot_id),
    neighborhoodUpdate: version.enrichment_id ? formatSnapshotDate(version.enrichment_id) : null,
  };
}

export const FRESHNESS_HINT = {
  current: "Recent enough for day-to-day decisions.",
  aging: "Over a month old. Check the official NYC Health record before acting.",
  stale: "Over two months old. Re-inspections since then are missing.",
  unknown: "Date unavailable.",
};
