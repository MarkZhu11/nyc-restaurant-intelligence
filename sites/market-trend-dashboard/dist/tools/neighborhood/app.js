import {
  readableIdDate,
  readableIsoDate,
  demandProvenance,
  demandSummary,
  openingsAlignmentNote,
  CUISINE_FACTOR_ID,
  defaultWeights,
  formatDecimal,
  formatFactorValue,
  formatInteger,
  formatMoney,
  formatShare,
  gapPhrase,
  rankNeighborhoods,
  rankingCsv,
  topDrivers,
} from "./lib/opportunity.mjs";
import { csvFilename, downloadCsv } from "./lib/csv.mjs";
import { boroughBadge } from "../restaurant/lib/borough.mjs";

const PAGE_SIZE = 40;

const STATE = {
  report: null,
  source: "",
  weights: {},
  cuisine: "",
  cuisineWeight: 40,
  borough: "",
  selected: null,
  showAll: false,
};

const $ = (selector) => document.querySelector(selector);

function element(tag, className, text) {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (text != null) node.textContent = text;
  return node;
}

// The ranking is published with the site as a validated snapshot. The Supabase view that could
// serve it live (neighborhood_opportunity_latest_api) is not deployed, and asking for it only
// produced a 404 on every visit.
async function loadReport() {
  const response = await fetch("./data/neighborhood_opportunity.json");
  if (!response.ok) throw new Error(`neighborhood_opportunity.json ${response.status}`);
  return { report: await response.json(), source: "Validated snapshot" };
}

function factorLabel(id) {
  if (id === CUISINE_FACTOR_ID) return `${STATE.cuisine} gap`;
  return STATE.report.factors.find((f) => f.id === id)?.label ?? id;
}

function renderControls() {
  const { report } = STATE;
  const cuisineSelect = $("#cuisine-select");
  for (const cuisine of report.cuisines) {
    const option = element("option", null, cuisine);
    option.value = cuisine;
    cuisineSelect.append(option);
  }
  const boroughs = [...new Set(report.neighborhoods.map((n) => n.borough))].sort();
  const boroughSelect = $("#borough-select");
  for (const borough of boroughs) {
    const option = element("option", null, borough);
    option.value = borough;
    boroughSelect.append(option);
  }

  const sliders = $("#weight-sliders");
  sliders.replaceChildren();
  for (const factor of report.factors) {
    const label = element("label", "no-field");
    const head = element("span", null, `${factor.label} `);
    const out = element("output", null, String(STATE.weights[factor.id]));
    head.append(out);
    const input = document.createElement("input");
    Object.assign(input, { type: "range", min: 0, max: 100, step: 5 });
    input.value = STATE.weights[factor.id];
    input.dataset.factor = factor.id;
    input.addEventListener("input", () => {
      STATE.weights[factor.id] = Number(input.value);
      out.textContent = input.value;
      render();
    });
    const hint = element(
      "small",
      null,
      `${factor.direction === "lower_is_better" ? "Lower is better" : "Higher is better"} · ${factor.description}`,
    );
    label.append(head, input, hint);
    sliders.append(label);
  }

  cuisineSelect.addEventListener("change", () => {
    STATE.cuisine = cuisineSelect.value;
    $("#cuisine-weight-field").hidden = !STATE.cuisine;
    render();
  });
  $("#cuisine-weight").addEventListener("input", (event) => {
    STATE.cuisineWeight = Number(event.target.value);
    $("#cuisine-weight-out").textContent = event.target.value;
    render();
  });
  boroughSelect.addEventListener("change", () => {
    STATE.borough = boroughSelect.value;
    render();
  });
  $("#reset-weights").addEventListener("click", () => {
    STATE.weights = defaultWeights(report);
    for (const input of sliders.querySelectorAll("input")) {
      input.value = STATE.weights[input.dataset.factor];
      input.previousElementSibling.querySelector("output").textContent = input.value;
    }
    render();
  });
}

// Example buttons and ?cuisine=Thai&borough=Queens links set the same controls a user would.
function applyFilters({ cuisine = "", borough = "" }) {
  const { report } = STATE;
  const cuisineSelect = $("#cuisine-select");
  const boroughSelect = $("#borough-select");
  cuisineSelect.value = report.cuisines.includes(cuisine) ? cuisine : "";
  boroughSelect.value = [...boroughSelect.options].some((o) => o.value === borough) ? borough : "";
  cuisineSelect.dispatchEvent(new Event("change"));
  boroughSelect.dispatchEvent(new Event("change"));
}

function bindExamples() {
  for (const button of document.querySelectorAll(".no-example")) {
    if (!STATE.report.cuisines.includes(button.dataset.cuisine)) {
      button.hidden = true;
      continue;
    }
    button.addEventListener("click", () => {
      applyFilters({ cuisine: button.dataset.cuisine, borough: button.dataset.borough });
      const url = new URL(window.location.href);
      url.searchParams.set("cuisine", button.dataset.cuisine);
      if (button.dataset.borough) url.searchParams.set("borough", button.dataset.borough);
      else url.searchParams.delete("borough");
      window.history.replaceState({}, "", url);
      $("#ranking-title").scrollIntoView({ behavior: "smooth", block: "start" });
    });
  }
  const params = new URLSearchParams(window.location.search);
  if (params.get("cuisine") || params.get("borough")) {
    applyFilters({ cuisine: params.get("cuisine") ?? "", borough: params.get("borough") ?? "" });
  }
}

function renderProvenance() {
  const { report } = STATE;
  const stamp = $("#provenance");
  const items = [
    ["Source", STATE.source],
    ["Inspection update", readableIdDate(report.restaurant_snapshot_id), report.restaurant_snapshot_id],
    ["Neighborhood data", readableIdDate(report.enrichment_id), report.enrichment_id],
    ["ACS", `${report.acs_vintage} 5-year`],
    ...demandProvenance(report.demand_sources),
    ["Built", readableIsoDate(report.generated_at_utc)],
  ];
  stamp.replaceChildren(
    ...items.flatMap(([k, v, id]) => {
      const dd = element("dd", "mono", v);
      if (id) dd.title = id;
      return [element("dt", null, k), dd];
    }),
  );
  $("#data-source").textContent = STATE.source;
  $("#limitations").replaceChildren(...report.limitations.map((t) => element("li", null, t)));

  const bt = report.backtest;
  if (bt?.status === "ok" && bt.gap_lift != null) {
    $("#backtest-note").textContent =
      ` Back-test: restaurants that opened in the year to ${bt.latest_first_inspection} ` +
      `went into flagged gaps at ${bt.gap_lift}× the rate their size predicts, and into ` +
      `already crowded cuisine cells at ${bt.oversupplied_lift}×. New operators cluster; ` +
      `they do not fill these gaps on their own.` +
      openingsAlignmentNote(bt);
  }
}

function gapChips(row) {
  const wrap = element("span", "no-chips");
  if (STATE.cuisine && row.cell) {
    const chip = element("span", row.cell.isGap ? "no-chip is-gap" : "no-chip", gapPhrase(row.cell));
    wrap.append(chip);
    return wrap;
  }
  for (const gap of row.top_gaps.slice(0, 3)) {
    wrap.append(
      element("span", "no-chip", `${gap.cuisine} ${gap.observed}/${formatDecimal(gap.expected, 0)}`),
    );
  }
  if (!row.top_gaps.length) wrap.append(element("span", "no-muted", "—"));
  return wrap;
}

function renderTable(rows) {
  const body = $("#ranking-body");
  const visible = STATE.showAll ? rows : rows.slice(0, PAGE_SIZE);
  body.replaceChildren(
    ...visible.map((row) => {
      const tr = element("tr", row.nta_code === STATE.selected ? "is-selected" : "");
      tr.tabIndex = 0;
      tr.addEventListener("click", () => select(row.nta_code));
      tr.addEventListener("keydown", (event) => {
        if (event.key === "Enter" || event.key === " ") {
          event.preventDefault();
          select(row.nta_code);
        }
      });
      const name = element("td");
      const badge = boroughBadge(row.borough, { size: "sm" });
      const title = element("strong", null, row.nta_name);
      if (badge) title.prepend(badge, " ");
      name.append(
        title,
        element("span", "no-code mono", `${row.nta_code} · ${row.borough}`),
      );
      const score = element("td", "score-col");
      const bar = element("span", "no-score");
      const fill = element("span", "no-score-fill");
      fill.style.width = `${row.score}%`;
      bar.append(fill);
      score.append(element("span", "mono", formatDecimal(row.score, 1)), bar);
      const drivers = topDrivers(row);
      if (drivers.length) {
        const why = element("span", "why-inline");
        why.append(element("span", null, "Mostly"), document.createTextNode(" "));
        drivers.forEach((driver, i) => {
          if (i) why.append(document.createTextNode(" · "));
          why.append(element("span", null, factorLabel(driver.id)));
        });
        score.append(why);
      }
      const gaps = element("td");
      gaps.append(gapChips(row));
      const cell = (className, text, label) => {
        const td = element("td", className, text);
        td.dataset.label = label;
        return td;
      };
      name.classList.add("card-title");
      score.dataset.label = "Score";
      gaps.dataset.label = $("#gap-col-head").textContent;
      tr.append(
        element("td", "num mono card-corner", String(row.rank)),
        name,
        score,
        cell("num mono", formatInteger(row.population), "Residents"),
        cell("num mono", formatMoney(row.median_income_approx), "Income*"),
        cell("num mono", formatInteger(row.daytime_workers), "Workers"),
        cell("num mono", formatDecimal(row.restaurants_per_1000_daytime, 2), "Rest. / 1k*"),
        gaps,
      );
      return tr;
    }),
  );
  if (!STATE.showAll && rows.length > PAGE_SIZE) {
    const tr = element("tr", "no-more");
    const td = element("td");
    td.colSpan = 7;
    const button = element("button", "no-reset", `Show all ${rows.length}`);
    button.type = "button";
    button.addEventListener("click", () => {
      STATE.showAll = true;
      render();
    });
    td.append(button);
    tr.append(td);
    body.append(tr);
  }
}

function renderDetail(rows) {
  const panel = $("#detail");
  const row = rows.find((r) => r.nta_code === STATE.selected);
  if (!row) {
    panel.hidden = true;
    return;
  }
  panel.hidden = false;
  $("#detail-kicker").textContent = `${row.nta_code} · ${row.borough} · rank ${row.rank} of 197`;
  $("#detail-title").textContent = row.nta_name;
  $("#detail-sub").textContent =
    `${formatInteger(row.population)} residents · ${row.restaurant_count} restaurants · ` +
    `${formatDecimal(row.restaurants_per_1000, 2)} per 1,000 · income ≈ ${formatMoney(row.median_income_approx)} · ` +
    `walk/transit commuters ${formatShare(row.walk_transit_share)} · ` +
    `${formatDecimal(row.recent_openings_per_1000, 2)} openings per 1,000 in the last year` +
    demandSummary(row);

  const factors = $("#detail-factors");
  factors.replaceChildren(
    ...Object.entries(row.contributions).map(([id, points]) => {
      const li = element("li");
      const pct = Math.round((row.percentiles[id] ?? 0) * 100);
      const value =
        id === CUISINE_FACTOR_ID ? gapPhrase(row.cell) : formatFactorValue(id, row);
      li.append(
        element("span", "no-bar-label", factorLabel(id)),
        element("span", "no-bar-value mono", value),
      );
      const bar = element("span", "no-bar");
      const fill = element("span", "no-bar-fill");
      fill.style.width = `${pct}%`;
      bar.append(fill);
      li.append(bar, element("span", "no-bar-pts mono", `p${pct} · +${formatDecimal(points, 1)}`));
      return li;
    }),
  );

  renderDetailSources(row);

  const gaps = $("#detail-gaps");
  gaps.replaceChildren(
    ...row.top_gaps.map((gap) => {
      const tr = element("tr");
      tr.append(
        element("td", null, gap.cuisine),
        element("td", "num mono", String(gap.observed)),
        element("td", "num mono", formatDecimal(gap.expected, 1)),
        element("td", "num mono", formatShare(gap.peer_presence)),
      );
      return tr;
    }),
  );
  $("#detail-gap-empty").hidden = row.top_gaps.length > 0;
  $("#detail-peers").replaceChildren(
    ...row.peers.map((peer) => {
      const li = element("li");
      const button = element("button", "no-peer", peer.nta_name);
      button.type = "button";
      button.addEventListener("click", () => select(peer.nta_code));
      li.append(button);
      return li;
    }),
  );
}

// Where each number behind the score comes from, and how old it is.
function renderDetailSources(row) {
  const { report } = STATE;
  const demand = report.demand_sources ?? {};
  const used = new Set(Object.keys(row.contributions ?? {}));
  const items = [];
  if (used.has("population") || used.has("median_income_approx")) {
    items.push(["Residents and income", `Census ACS ${report.acs_vintage} 5-year`]);
  }
  if (used.has("daytime_workers") && demand.lodes_year) {
    items.push(["Daytime workers", `LEHD LODES ${demand.lodes_year}`]);
  }
  if (used.has("subway_riders_daily") && demand.ridership_window_start) {
    items.push([
      "Subway riders",
      `MTA ridership, ${readableIsoDate(demand.ridership_window_start)} – ${readableIsoDate(demand.ridership_window_end)}`,
    ]);
  }
  items.push(["Restaurants", `NYC DOHMH inspections, update ${readableIdDate(report.restaurant_snapshot_id)}`]);
  items.push(["Ranking built", readableIsoDate(report.generated_at_utc)]);
  const list = $("#detail-sources");
  list.replaceChildren(
    element("dt", "why-sources-title", "Data sources and dates"),
    element("dd", null, ""),
    ...items.flatMap(([k, v]) => [element("dt", null, k), element("dd", null, v)]),
  );
}

// The map layer and colour scales are shared with the restaurant tools,
// deployed beside this page under tools/.
let visuals = null;
let opportunityMap = null;
let mapBorough = null;
const EXCLUSION_LABELS = {
  non_residential_nta: "Park, airport, cemetery or other non-residential area",
};

async function renderMap() {
  const container = $("#opportunity-map");
  if (!container) return;
  try {
    visuals ??= await Promise.all([import("../restaurant/map.js"), import("../restaurant/lib/geo.mjs")]).then(
      ([map, geo]) => ({ ...map, ...geo }),
    );
  } catch {
    container.textContent = "The map could not be loaded.";
    return;
  }
  opportunityMap ??= visuals.createMap(container, {
    view: visuals.CITY_VIEW,
    ariaLabel: "Neighborhood opportunity score map",
  });
  const all = rankNeighborhoods(STATE.report, STATE.weights, {
    cuisine: STATE.cuisine || null,
    cuisineWeight: STATE.cuisineWeight,
    borough: null,
  });
  const byCode = new Map(all.map((row) => [row.nta_code, row]));
  const excluded = new Map((STATE.report.excluded || []).map((row) => [row.nta_code, row]));
  const scale = visuals.buildChoroplethScale(
    all.map((row) => row.score),
    { ramp: visuals.RAMPS.green, format: (value) => Math.round(value) },
  );
  opportunityMap.setChoropleth({
    valueFor: (code) => byCode.get(code)?.score ?? null,
    colorFor: scale.colorFor,
    tooltip(code) {
      const row = byCode.get(code);
      if (row) {
        const gap = STATE.cuisine ? ` · ${STATE.cuisine}: ${gapPhrase(row.cell)}` : "";
        return `Score ${formatDecimal(row.score, 1)} · rank ${row.rank} of ${all.length}${gap}`;
      }
      const reason = excluded.get(code)?.reason;
      return reason ? `Not ranked: ${EXCLUSION_LABELS[reason] ?? reason.replaceAll("_", " ")}` : "Not ranked";
    },
    onSelect(code) {
      if (byCode.has(code)) select(code);
    },
  });
  const selected = byCode.get(STATE.selected);
  opportunityMap.highlightNtas(selected ? [selected.nta_code] : []);
  if (mapBorough !== STATE.borough) {
    mapBorough = STATE.borough;
    if (STATE.borough) {
      opportunityMap.ready
        .then(() => opportunityMap.fitNtas(opportunityMap.ntaCodes(STATE.borough), { maxZoom: 13 }))
        .catch(() => {});
    } else {
      opportunityMap.showCity();
    }
  }
  $("#opportunity-legend").replaceChildren(
    visuals.buildLegend({
      title: STATE.cuisine ? `Opportunity score with the ${STATE.cuisine} gap` : "Opportunity score (0–100)",
      items: [...scale.legend, { color: visuals.NO_DATA_FILL, label: "Not ranked" }],
      note: "Quantile classes across the ranked neighborhoods. Darker means a higher score. Demand is measured only through worker and subway proxies.",
    }),
  );
}

function select(code) {
  STATE.selected = code;
  render();
  $("#detail").scrollIntoView({ behavior: "smooth", block: "start" });
}

function currentRows() {
  return rankNeighborhoods(STATE.report, STATE.weights, {
    cuisine: STATE.cuisine || null,
    cuisineWeight: STATE.cuisineWeight,
    borough: STATE.borough || null,
  });
}

function exportRanking() {
  if (!STATE.report) return;
  const rows = currentRows();
  if (!rows.length) return;
  const csv = rankingCsv(rows, STATE.report, {
    weights: STATE.weights,
    cuisine: STATE.cuisine || null,
    cuisineWeight: STATE.cuisineWeight,
  });
  downloadCsv(
    csvFilename("neighborhood-opportunity", STATE.cuisine, STATE.borough, STATE.report.restaurant_snapshot_id),
    csv,
  );
}

function render() {
  const rows = rankNeighborhoods(STATE.report, STATE.weights, {
    cuisine: STATE.cuisine || null,
    cuisineWeight: STATE.cuisineWeight,
    borough: STATE.borough || null,
  });
  $("#ranking-title").textContent = STATE.cuisine
    ? `Where to open: ${STATE.cuisine}`
    : "Neighborhood ranking";
  $("#gap-col-head").textContent = STATE.cuisine
    ? `${STATE.cuisine}: here vs peer rate`
    : "Top supply gaps (here / at peer rate)";
  $("#ranking-sub").textContent = rows.length
    ? `${rows.length} neighborhoods${STATE.borough ? ` in ${STATE.borough}` : ""}. Ranks are city-wide. Select a row for the breakdown.`
    : "All weights are zero. Raise at least one weight.";
  renderTable(rows);
  renderDetail(rows);
  renderMap();
}

async function main() {
  try {
    const { report, source } = await loadReport();
    STATE.report = report;
    STATE.source = source;
    STATE.weights = defaultWeights(report);
    renderControls();
    renderProvenance();
    $("#ranking-download")?.addEventListener("click", exportRanking);
    render();
    bindExamples();
    import("../restaurant/lib/glossary.mjs")
      .then(({ enhanceTerms }) => enhanceTerms())
      .catch(() => {}); // terms stay plain underlined text if the module is unavailable
  } catch (error) {
    $("#ranking-sub").textContent = `Could not load the opportunity data (${error.message}).`;
    const next = element("ul", "next-step-list");
    const retry = element("button", "linklike", "Reload this page");
    retry.type = "button";
    retry.addEventListener("click", () => window.location.reload());
    const retryItem = element("li");
    retryItem.append(retry, document.createTextNode(". The ranking is a file published with the site, so this is usually a dropped connection."));
    const risk = element("a", null, "Rank one neighborhood by inspection risk");
    risk.href = "../restaurant/index.html?tool=risk";
    const riskItem = element("li");
    riskItem.append(risk, document.createTextNode(" instead, which uses the live data service."));
    next.append(retryItem, riskItem);
    $("#ranking-sub").after(next);
    $("#data-source").textContent = "Unavailable";
  }
}

// Members-only: the ranking loads once the visitor is signed in (or when the site has no
// sign-in at all). Signed-out visitors see the sign-in card from index.html instead.
async function start() {
  let gate;
  try {
    gate = await import("../restaurant/lib/auth.mjs");
  } catch {
    main(); // without the sign-in module there is nothing to sign in to
    return;
  }
  if (!gate.membersUnlocked(gate.auth)) $("#data-source").textContent = "Sign in to load";
  gate.whenUnlocked(gate.auth, () => main());
}

start();
