// "Data as of" line shown under the app bar on every page (home, tools, about, sign-in).
//
// Markup: <p class="data-stamp" data-data-stamp="inspections news"></p>
// Kinds:  inspections  restaurant inspections in Supabase (live, via the Edge Function)
//         news         Market Trends headlines (data-status.json, rebuilt every morning)
//         opportunity  Neighborhood opportunity snapshot (data-status.json)
//         changes      The two snapshots "What changed" compares (data-status.json)
//
// Each label and date is its own element, so the page translator handles them like any other
// text. Dates use the "Oct 30, 2026" form that the translator already knows.

import { formatDate } from "./metrics.mjs";
import { SUPABASE_URL } from "./auth-config.mjs";

const STATUS_URL = new URL("../../../data-status.json", import.meta.url);
const CACHE_KEY = "ri-data-version";
const CACHE_MS = 30 * 60 * 1000;

export const STAMP_LABELS = {
  inspections: "Inspections",
  inspectionUpdate: "Inspection update",
  neighborhood: "Neighborhood data",
  news: "News",
  opportunity: "Neighborhood ranking",
  changes: "Snapshots compared",
};

// "20261104T160158Z" or "2026-11-04…" -> "2026-11-04"
export function isoDay(value) {
  const text = String(value ?? "");
  const iso = /^(\d{4}-\d{2}-\d{2})/.exec(text);
  if (iso) return iso[1];
  const id = /^(\d{4})(\d{2})(\d{2})T/.exec(text);
  return id ? `${id[1]}-${id[2]}-${id[3]}` : null;
}

/**
 * Turn the loaded sources into [label, date text, tooltip] rows for the kinds a page asked for.
 * A source that failed to load is left out rather than shown as a guess.
 */
export function stampItems(kinds, { version = null, status = null } = {}) {
  const items = [];
  for (const kind of kinds) {
    if (kind === "inspections" && version?.data_as_of_date) {
      items.push({
        label: STAMP_LABELS.inspections,
        value: formatDate(isoDay(version.data_as_of_date)),
        title: `NYC DOHMH inspections; snapshot ${version.snapshot_id ?? "unknown"}`,
      });
      if (version.enrichment_id) {
        items.push({ label: STAMP_LABELS.neighborhood, value: formatDate(isoDay(version.enrichment_id)), title: version.enrichment_id });
      }
    }
    if (kind === "news" && status?.news?.as_of) {
      items.push({
        label: STAMP_LABELS.news,
        value: formatDate(status.news.as_of),
        title: status.news.latest_headline ? `Newest headline ${status.news.latest_headline}` : "",
      });
    }
    if (kind === "opportunity" && status?.opportunity?.inspection_update) {
      items.push({ label: STAMP_LABELS.inspectionUpdate, value: formatDate(status.opportunity.inspection_update), title: "" });
      if (status.opportunity.neighborhood_data) {
        items.push({ label: STAMP_LABELS.neighborhood, value: formatDate(status.opportunity.neighborhood_data), title: "" });
      }
    }
    if (kind === "changes" && status?.changes?.current_through) {
      items.push({
        label: STAMP_LABELS.changes,
        value: `${formatDate(status.changes.previous_through)} → ${formatDate(status.changes.current_through)}`,
        title: "",
      });
    }
  }
  return items;
}

function readCache(storage, now) {
  try {
    const cached = JSON.parse(storage?.getItem(CACHE_KEY) ?? "null");
    if (cached && now - cached.at < CACHE_MS && cached.version) return cached.version;
  } catch {
    // ignore a broken cache entry
  }
  return null;
}

/** The current inspection data version from Supabase, cached for the browser tab. */
export async function loadInspectionVersion({
  fetchImpl = globalThis.fetch,
  storage = globalThis.sessionStorage,
  supabaseUrl = SUPABASE_URL,
  now = Date.now(),
} = {}) {
  const cached = readCache(storage, now);
  if (cached) return cached;
  if (!supabaseUrl) return null;
  const url = new URL(`${String(supabaseUrl).replace(/\/$/, "")}/functions/v1/restaurant-comparison`);
  url.searchParams.set("action", "neighborhoods");
  const response = await fetchImpl(url, { headers: { Accept: "application/json" } });
  if (!response.ok) return null;
  const body = await response.json();
  const version = body?.dataVersion ?? null;
  if (version) {
    try {
      storage?.setItem(CACHE_KEY, JSON.stringify({ at: now, version }));
    } catch {
      // private mode
    }
  }
  return version;
}

/** Let a tool that already has the data version share it, so no second request is made. */
export function rememberInspectionVersion(version, { storage = globalThis.sessionStorage, now = Date.now() } = {}) {
  if (!version) return;
  try {
    storage?.setItem(CACHE_KEY, JSON.stringify({ at: now, version }));
  } catch {
    // private mode
  }
  document.dispatchEvent(new CustomEvent("ri:data-version", { detail: { version } }));
}

async function loadStatus(fetchImpl = globalThis.fetch) {
  const response = await fetchImpl(STATUS_URL, { cache: "no-cache" });
  if (!response.ok) return null;
  return response.json();
}

function el(tag, className, text) {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (text != null) node.textContent = text;
  return node;
}

function render(container, items) {
  if (!items.length) {
    container.hidden = true;
    return;
  }
  container.hidden = false;
  const aboutHref = container.dataset.aboutHref ?? new URL("../../../about.html#sources", import.meta.url).href;
  const parts = [el("span", "data-stamp-lead", "Data as of")];
  for (const item of items) {
    const span = el("span", "data-stamp-item");
    const label = el("span", "data-stamp-label", item.label);
    const value = el("time", "data-stamp-value", item.value);
    if (item.title) span.title = item.title;
    span.append(label, value);
    parts.push(span);
  }
  const link = el("a", "data-stamp-link", "Sources and update schedule");
  link.href = aboutHref;
  parts.push(link);
  container.replaceChildren(...parts);
}

export async function mountDataStamps(root = document, { retryMs = 4000 } = {}) {
  const containers = [...root.querySelectorAll("[data-data-stamp]")];
  if (!containers.length) return;
  const kinds = new Set(containers.flatMap((c) => c.dataset.dataStamp.split(/\s+/).filter(Boolean)));
  const needsStatus = ["news", "opportunity", "changes"].some((k) => kinds.has(k));
  const state = { version: null, status: null };
  const draw = () => {
    for (const container of containers) {
      render(container, stampItems(container.dataset.dataStamp.split(/\s+/), state));
    }
  };
  // A tool that loads its own data shares the version, which may arrive before ours does.
  document.addEventListener("ri:data-version", (event) => {
    state.version = event.detail?.version ?? state.version;
    draw();
  });
  const loadVersion = async () => {
    // The data service can answer a cold start with a 502; try once more before giving up.
    let version = await loadInspectionVersion().catch(() => null);
    if (!version && retryMs > 0) {
      await new Promise((resolve) => setTimeout(resolve, retryMs));
      version = await loadInspectionVersion().catch(() => null);
    }
    if (version && !state.version) {
      state.version = version;
      draw();
    }
  };
  const loadAndDrawStatus = async () => {
    state.status = await loadStatus().catch(() => null);
    draw();
  };
  await Promise.all([
    kinds.has("inspections") ? loadVersion() : null,
    needsStatus ? loadAndDrawStatus() : null,
  ]);
  draw();
}

if (typeof document !== "undefined" && !globalThis.__RI_NO_AUTOMOUNT__) {
  mountDataStamps().catch(() => {});
}
