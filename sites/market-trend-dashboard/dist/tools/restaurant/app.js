import {
  buildTrendGeometry,
  formatDate,
  formatDays,
  formatNumber,
  formatOutdoorStatus,
  formatPercent,
  gradeTone,
  groupBy,
  scoreTone,
  sharedScoreDomain,
} from "./lib/metrics.mjs";
import {
  formatRiskBand,
  formatRiskObserved,
  riskTone,
} from "./lib/risk.mjs";
import {
  bestIndexes,
  buildComparisonTakeaways,
  buildRiskVerdict,
  isMainDriver,
  rankRiskDrivers,
  riskWhy,
} from "./lib/insights.mjs";
import { enhanceTerms } from "./lib/glossary.mjs";
import { FRESHNESS_HINT, freshnessSummary } from "./lib/freshness.mjs";
import { rememberInspectionVersion } from "./lib/data-stamp.mjs";
import { auth, membersUnlocked } from "./lib/auth.mjs";
import {
  driverWidth,
  formatModelValue,
  formatProbability,
  modelEvidenceNote,
  modelFeatureLabel,
  modelHeadline,
  splitDrivers,
} from "./lib/risk-model.mjs";
import { initReportGenerator } from "./report.js";
import { initOutdoorAnalyzer } from "./outdoor.js";
import { initNeighborhoodTriage } from "./triage.js";
import { attachRestaurantSearch, recordRecentRestaurant } from "./search.js";
import { parseCamisList, sameSelection } from "./lib/search-ui.mjs";
import {
  SERIES_COLORS,
  TONE_COLORS,
  distanceMeters,
  formatDistance,
  restaurantPoint,
} from "./lib/geo.mjs";
import { createMap } from "./map.js";
import { buildMetricSmallMultiples } from "./charts.js";
import { createLocationLookup } from "./locations.js";

const config = window.APP_CONFIG ?? {};
const functionUrl = config.SUPABASE_URL
  ? `${String(config.SUPABASE_URL).replace(/\/$/, "")}/functions/v1/restaurant-comparison`
  : "";

const elements = {
  toolTabs: [...document.querySelectorAll("[data-tool]")],
  comparisonTool: document.querySelector("#comparison-tool"),
  riskTool: document.querySelector("#risk-tool"),
  reportTool: document.querySelector("#report-tool"),
  outdoorTool: document.querySelector("#outdoor-tool"),
  search: document.querySelector("#restaurant-search"),
  searchResults: document.querySelector("#search-results"),
  searchSpinner: document.querySelector("#search-spinner"),
  selected: document.querySelector("#selected-restaurants"),
  selectionCount: document.querySelector("#selection-count"),
  compareButton: document.querySelector("#compare-button"),
  pickerMessage: document.querySelector("#picker-message"),
  pickerPanel: document.querySelector(".picker-panel"),
  results: document.querySelector("#comparison-results"),
  dataVersion: document.querySelector("#data-version"),
  cards: document.querySelector("#restaurant-cards"),
  takeaways: document.querySelector("#comparison-takeaways"),
  metricsTable: document.querySelector("#metrics-table"),
  trendGrid: document.querySelector("#trend-grid"),
  violationGrid: document.querySelector("#violation-grid"),
  neighborhoodTable: document.querySelector("#neighborhood-table"),
  changeSelection: document.querySelector("#change-selection"),
  announcement: document.querySelector("#result-announcement"),
  errorPanel: document.querySelector("#error-panel"),
  errorMessage: document.querySelector("#error-message"),
  retryButton: document.querySelector("#retry-button"),
  riskSearch: document.querySelector("#risk-search"),
  riskSearchResults: document.querySelector("#risk-search-results"),
  riskSearchSpinner: document.querySelector("#risk-search-spinner"),
  riskSelected: document.querySelector("#risk-selected"),
  riskButton: document.querySelector("#risk-button"),
  riskPickerMessage: document.querySelector("#risk-picker-message"),
  riskResults: document.querySelector("#risk-results"),
  riskDataVersion: document.querySelector("#risk-data-version"),
  riskScoreRing: document.querySelector("#risk-score-ring"),
  riskScoreValue: document.querySelector("#risk-score-value"),
  riskBand: document.querySelector("#risk-band"),
  riskRestaurantName: document.querySelector("#risk-restaurant-name"),
  riskRestaurantDetail: document.querySelector("#risk-restaurant-detail"),
  riskVerdict: document.querySelector("#risk-verdict"),
  riskWhy: document.querySelector("#risk-why"),
  riskWhyDrivers: document.querySelector("#risk-why-drivers"),
  riskWhyDate: document.querySelector("#risk-why-date"),
  riskWhyMethod: document.querySelector("#risk-why-method"),
  riskComponents: document.querySelector("#risk-components"),
  riskComposition: document.querySelector("#risk-composition"),
  riskContext: document.querySelector("#risk-context"),
  riskPatterns: document.querySelector("#risk-patterns"),
  riskChangeSelection: document.querySelector("#risk-change-selection"),
  riskAnnouncement: document.querySelector("#risk-announcement"),
  riskErrorPanel: document.querySelector("#risk-error-panel"),
  riskErrorMessage: document.querySelector("#risk-error-message"),
  riskRetryButton: document.querySelector("#risk-retry-button"),
  resultsTitle: document.querySelector("#results-title"),
  riskResultsTitle: document.querySelector("#risk-results-title"),
  comparisonStale: document.querySelector("#comparison-stale"),
  comparisonStaleText: document.querySelector("#comparison-stale-text"),
  comparisonStaleButton: document.querySelector("#comparison-stale-button"),
  riskStale: document.querySelector("#risk-stale"),
  riskStaleText: document.querySelector("#risk-stale-text"),
  riskStaleButton: document.querySelector("#risk-stale-button"),
  comparisonMap: document.querySelector("#comparison-map"),
  comparisonMapSide: document.querySelector("#comparison-map-side"),
  comparisonCharts: document.querySelector("#comparison-charts"),
  riskMap: document.querySelector("#risk-map"),
  riskModelSection: document.querySelector("#risk-model-section"),
  riskModelLock: document.querySelector("#risk-model-lock"),
  riskModelProbability: document.querySelector("#risk-model-probability"),
  riskModelHeadline: document.querySelector("#risk-model-headline"),
  riskModelEvidence: document.querySelector("#risk-model-evidence"),
  riskModelRaises: document.querySelector("#risk-model-raises"),
  riskModelLowers: document.querySelector("#risk-model-lowers"),
  riskModelValidation: document.querySelector("#risk-model-validation"),
  riskMapNote: document.querySelector("#risk-map-note"),
  copyLinkButtons: [...document.querySelectorAll("[data-copy-link]")],
  toast: document.querySelector("#toast"),
};

const state = {
  selected: [],
  lastComparedIds: [],
  lastComparedNames: [],
  hasComparisonResults: false,
};

const riskState = {
  selected: null,
  lastAnalyzedId: null,
  lastAnalyzedName: null,
};

let reportGenerator;
let outdoorAnalyzer;
let neighborhoodTriage;
let comparisonMap = null;
let riskMap = null;
const locations = createLocationLookup({ functionUrl, requestJson: (...args) => requestJson(...args) });

function createElement(tag, className, text) {
  const element = document.createElement(tag);
  if (className) element.className = className;
  if (text !== undefined && text !== null) element.textContent = String(text);
  return element;
}

function setBusy(button, busy, label) {
  button.disabled = busy || state.selected.length < 2;
  button.classList.toggle("is-loading", busy);
  if (label) button.firstChild.textContent = label;
}

async function requestJson(url, options = {}) {
  const { signal, timeoutMs = 15_000, ...fetchOptions } = options;
  const timeoutSignal = AbortSignal.timeout(timeoutMs);
  const requestSignal = signal
    ? AbortSignal.any([signal, timeoutSignal])
    : timeoutSignal;

  let response;
  try {
    response = await fetch(url, {
      method: "GET",
      headers: { Accept: "application/json" },
      ...fetchOptions,
      signal: requestSignal,
    });
  } catch (error) {
    if (error.name === "TimeoutError") {
      throw new Error("The data service took too long to respond. Please try again.");
    }
    throw error;
  }

  let body;
  try {
    body = await response.json();
  } catch {
    body = null;
  }

  if (!response.ok) {
    throw new Error(body?.error ?? `Request failed with status ${response.status}.`);
  }
  return body;
}

function selectRestaurant(restaurant) {
  if (state.selected.length >= 4) {
    elements.pickerMessage.textContent = "Remove a restaurant before selecting another.";
    return;
  }
  if (state.selected.some((selected) => selected.camis === restaurant.camis)) return;

  state.selected.push(restaurant);
  renderSelectedRestaurants();
  if (state.selected.length < 4) elements.search.focus({ preventScroll: true });
  else elements.compareButton.focus();
}

function removeRestaurant(camis) {
  state.selected = state.selected.filter((restaurant) => restaurant.camis !== camis);
  renderSelectedRestaurants();
  elements.search.focus({ preventScroll: true });
}

function selectionHint(count) {
  if (count === 1) return "Add one more restaurant to compare.";
  if (count >= 4) return "Four is the maximum. Remove one to add another.";
  return "";
}

function updateComparisonStale() {
  const current = state.selected.map((restaurant) => restaurant.camis);
  const stale = state.hasComparisonResults && !sameSelection(current, state.lastComparedIds);
  elements.comparisonStale.hidden = !stale;
  elements.results.classList.toggle("is-stale", stale);
  if (!stale) return;
  const names = state.lastComparedNames.join(", ");
  elements.comparisonStaleText.textContent = current.length < 2
    ? `Your selection changed. These results still show ${names}. Add a restaurant to compare again.`
    : `Your selection changed. These results still show ${names}.`;
  elements.comparisonStaleButton.hidden = current.length < 2;
}

function renderSelectedRestaurants() {
  elements.selected.replaceChildren();
  elements.selectionCount.textContent = `${state.selected.length} of 4 selected`;
  elements.compareButton.disabled = state.selected.length < 2;
  elements.pickerMessage.textContent = selectionHint(state.selected.length);
  elements.search.placeholder = state.selected.length >= 4
    ? "Remove a restaurant to add another"
    : "Try “Joe's Pizza” or “10001”";
  updateComparisonStale();

  if (state.selected.length === 0) {
    elements.selected.append(
      createElement("p", "selection-placeholder", "Select at least two restaurants to begin."),
    );
    return;
  }

  state.selected.forEach((restaurant, index) => {
    const chip = createElement("div", `selected-chip series-${index + 1}`);
    const order = createElement("span", "selected-order", index + 1);
    const copy = createElement("span", "selected-copy");
    copy.append(
      createElement("strong", "", restaurant.dba || "Unnamed restaurant"),
      createElement(
        "small",
        "",
        [restaurant.boro, restaurant.cuisine_description, `CAMIS ${restaurant.camis}`]
          .filter(Boolean)
          .join(" · "),
      ),
    );
    const remove = createElement("button", "remove-selection", "×");
    remove.type = "button";
    remove.setAttribute("aria-label", `Remove ${restaurant.dba || restaurant.camis}`);
    remove.addEventListener("click", () => removeRestaurant(restaurant.camis));
    chip.append(order, copy, remove);
    elements.selected.append(chip);
  });
}

function metricBadge(value, tone = "neutral") {
  return createElement("span", `metric-badge ${tone}`, value);
}

function renderRestaurantCards(restaurants) {
  elements.cards.replaceChildren();

  restaurants.forEach((restaurant, index) => {
    const card = createElement("article", "restaurant-card");
    card.classList.add(`series-${index + 1}`);

    const top = createElement("div", "restaurant-card-top");
    top.append(
      createElement("span", "restaurant-number", index + 1),
      metricBadge(
        restaurant.latest_grade ? `Grade ${restaurant.latest_grade}` : "Grade unavailable",
        gradeTone(restaurant.latest_grade),
      ),
    );

    const title = createElement("h3", "", restaurant.dba || "Unnamed restaurant");
    const cuisine = createElement(
      "p",
      "restaurant-cuisine",
      restaurant.cuisine_description || "Cuisine unavailable",
    );
    const address = createElement(
      "p",
      "restaurant-address",
      [restaurant.address, restaurant.boro, restaurant.zipcode].filter(Boolean).join(", ") || "Address unavailable",
    );

    const scoreBlock = createElement("div", "latest-score-block");
    const latestScore = restaurant.latest_scored_score ?? restaurant.latest_score;
    const scoreValue = metricBadge(
      formatNumber(latestScore, { integer: true }),
      scoreTone(latestScore),
    );
    scoreValue.classList.add("score-value");
    const scoreCopy = createElement("span", "score-copy");
    scoreCopy.append(
      createElement("strong", "", "Latest scored inspection"),
      createElement(
        "small",
        "",
        formatDate(restaurant.latest_scored_inspection_date ?? restaurant.latest_inspection_date),
      ),
    );
    scoreBlock.append(scoreValue, scoreCopy);

    const meta = createElement("dl", "restaurant-meta");
    [
      ["CAMIS", restaurant.camis],
      ["Latest type", restaurant.latest_inspection_type || "Unavailable"],
      ["Neighborhood", restaurant.nta_name || "Not matched"],
      ["Outdoor dining", formatOutdoorStatus(restaurant.outdoor_dining_status)],
    ].forEach(([label, value]) => {
      const row = createElement("div");
      row.append(createElement("dt", "", label), createElement("dd", "", value));
      meta.append(row);
    });

    card.append(top, title, cuisine, address, scoreBlock, meta);
    elements.cards.append(card);
  });
}

function renderComparisonTable(table, restaurants, rows) {
  const headRow = createElement("tr");
  headRow.append(createElement("th", "metric-name", "Metric"));
  restaurants.forEach((restaurant, index) => {
    const heading = createElement("th");
    heading.scope = "col";
    heading.classList.add(`series-${index + 1}`);
    heading.append(
      createElement("span", "column-marker", index + 1),
      createElement("span", "", restaurant.dba || restaurant.camis),
    );
    headRow.append(heading);
  });
  table.tHead.replaceChildren(headRow);

  const body = document.createDocumentFragment();
  rows.forEach((row) => {
    const tr = createElement("tr");
    const labelCell = createElement("th", "metric-name");
    labelCell.scope = "row";
    labelCell.append(createElement("span", "", row.label));
    if (row.help) labelCell.append(createElement("small", "", row.help));
    tr.append(labelCell);

    const best = row.best
      ? bestIndexes(restaurants.map((restaurant) => row.best.value(restaurant)), row.best.direction)
      : [];
    restaurants.forEach((restaurant, index) => {
      const cell = createElement("td");
      if (best.includes(index)) {
        cell.classList.add("is-best");
        cell.title = "Best value in this selection";
      }
      const rendered = row.render(restaurant);
      if (rendered instanceof Node) cell.append(rendered);
      else cell.textContent = rendered;
      tr.append(cell);
    });
    body.append(tr);
  });
  table.tBodies[0].replaceChildren(body);
}

function renderCoreMetrics(restaurants) {
  renderComparisonTable(elements.metricsTable, restaurants, [
    {
      label: "Latest grade",
      help: "Most recent inspection event",
      render: (r) => metricBadge(r.latest_grade || "—", gradeTone(r.latest_grade)),
    },
    {
      label: "Recent routine average",
      help: "Up to three latest routine initial inspections · lower is better",
      best: { value: (r) => r.recent_routine_mean_score, direction: "min" },
      render: (r) => metricBadge(
        formatNumber(r.recent_routine_mean_score),
        scoreTone(r.recent_routine_mean_score),
      ),
    },
    {
      label: "Latest scored inspection",
      help: "Lower is better",
      best: { value: (r) => r.latest_scored_score ?? r.latest_score, direction: "min" },
      render: (r) => {
        const value = r.latest_scored_score ?? r.latest_score;
        const wrapper = createElement("span", "stacked-value");
        wrapper.append(
          metricBadge(formatNumber(value, { integer: true }), scoreTone(value)),
          createElement("small", "", formatDate(r.latest_scored_inspection_date ?? r.latest_inspection_date)),
        );
        return wrapper;
      },
    },
    {
      label: "Days since last inspection",
      help: "Measured from the source record date",
      render: (r) => formatDays(r.days_since_last_inspection),
    },
    {
      label: "Inspection events",
      render: (r) => formatNumber(r.inspection_count, { integer: true }),
    },
    {
      label: "Critical inspection rate",
      help: "Events with ≥1 critical violation / all events · most scored inspections have one",
      best: { value: (r) => r.critical_inspection_rate, direction: "min" },
      render: (r) => formatPercent(r.critical_inspection_rate),
    },
    {
      label: "Repeated violation codes",
      help: "Codes seen in ≥2 inspection events",
      render: (r) => formatNumber(r.repeated_violation_code_count, { integer: true }),
    },
    {
      label: "Historical Grade A share",
      help: "A / valid A, B, or C grades",
      best: { value: (r) => r.grade_a_share, direction: "max" },
      render: (r) => formatPercent(r.grade_a_share),
    },
    {
      label: "Outdoor dining match",
      render: (r) => formatOutdoorStatus(r.outdoor_dining_status),
    },
    {
      label: "Same cuisine + NTA peers",
      help: "Other restaurants in the group · sample size, not a benchmark",
      render: (r) => formatNumber(r.peer_group_size, { integer: true }),
    },
  ]);
}

function svgElement(tag, attributes = {}) {
  const element = document.createElementNS("http://www.w3.org/2000/svg", tag);
  Object.entries(attributes).forEach(([name, value]) => element.setAttribute(name, String(value)));
  return element;
}

function renderTrendChart(restaurant, rows, index, domain) {
  const card = createElement("article", "trend-card");
  card.classList.add(`series-${index + 1}`);
  const heading = createElement("div", "trend-card-heading");
  heading.append(
    createElement("span", "column-marker", index + 1),
    createElement("h4", "", restaurant.dba || restaurant.camis),
  );
  card.append(heading);

  const geometry = buildTrendGeometry(rows, 360, 190, 34, domain);
  if (geometry.points.length === 0) {
    card.append(createElement("p", "chart-empty", "No scored inspections are available."));
    return card;
  }

  const svg = svgElement("svg", {
    viewBox: "0 0 360 190",
    role: "img",
    "aria-label": `${restaurant.dba || restaurant.camis} inspection score trend`,
  });
  svg.classList.add("trend-chart");

  const yFor = (value) => 34 + ((geometry.max - value) / (geometry.max - geometry.min)) * 122;
  [
    ["A", geometry.min, 13.5, "band-a"],
    ["B", 13.5, 27.5, "band-b"],
    ["C", 27.5, geometry.max, "band-c"],
  ].forEach(([label, low, high, className]) => {
    const top = yFor(Math.min(high, geometry.max));
    const bottom = yFor(Math.max(low, geometry.min));
    if (bottom - top <= 0) return;
    svg.append(svgElement("rect", { x: 34, y: top, width: 292, height: bottom - top, class: `grade-band ${className}` }));
    const text = svgElement("text", { x: 340, y: (top + bottom) / 2 + 4, "text-anchor": "middle", class: "band-label" });
    text.textContent = label;
    svg.append(text);
  });
  [13.5, 27.5].forEach((threshold) => {
    if (threshold <= geometry.min || threshold >= geometry.max) return;
    const y = yFor(threshold);
    svg.append(svgElement("line", { x1: 34, x2: 326, y1: y, y2: y, class: "grid-line" }));
  });

  const polyline = svgElement("polyline", {
    points: geometry.points.map((point) => `${point.x},${point.y}`).join(" "),
    class: "trend-line",
  });
  svg.append(polyline);

  geometry.points.forEach((point) => {
    const group = svgElement("g", { class: "trend-point" });
    const circle = svgElement("circle", { cx: point.x, cy: point.y, r: 5 });
    const title = svgElement("title");
    title.textContent = [
      `${formatDate(point.row.inspection_date)}: score ${point.row.score}`,
      point.row.inspection_type,
    ].filter(Boolean).join(" · ");
    circle.append(title);
    const score = svgElement("text", {
      x: point.x,
      y: point.y - 11,
      "text-anchor": "middle",
      class: "point-score",
    });
    score.textContent = String(point.row.score);
    group.append(circle, score);
    svg.append(group);
  });

  const first = geometry.points[0];
  const last = geometry.points.at(-1);
  [first, last].forEach((point, labelIndex) => {
    if (labelIndex === 1 && point === first) return;
    const date = svgElement("text", {
      x: point.x,
      y: 181,
      "text-anchor": labelIndex === 0 ? "start" : "end",
      class: "axis-label",
    });
    date.textContent = formatDate(point.row.inspection_date).replace(", 2026", "");
    svg.append(date);
  });

  card.append(svg);
  const latestPoint = geometry.points.at(-1);
  const priorPoint = geometry.points.at(-2);
  const latestChange = latestPoint && priorPoint
    ? latestPoint.row.score - priorPoint.row.score
    : null;
  const latestProgram = latestPoint?.row.inspection_type?.split("/")[0]?.trim();
  const priorProgram = priorPoint?.row.inspection_type?.split("/")[0]?.trim();
  const programsAreComparable = latestProgram && latestProgram === priorProgram;
  const trendText = latestChange === null
    ? "Not enough scored inspections to calculate the latest change."
    : !programsAreComparable
      ? "The latest scored events use different inspection programs; no change label is assigned."
    : latestChange > 0
      ? `Latest score worsened by ${latestChange} points.`
      : latestChange < 0
        ? `Latest score improved by ${Math.abs(latestChange)} points.`
        : "Latest score was unchanged from the prior scored event.";
  card.append(createElement("p", "trend-summary", trendText));
  return card;
}

function renderTrends(restaurants, inspections) {
  elements.trendGrid.replaceChildren();
  const grouped = groupBy(inspections, "camis");
  const domain = sharedScoreDomain(inspections);
  restaurants.forEach((restaurant, index) => {
    elements.trendGrid.append(
      renderTrendChart(restaurant, grouped.get(String(restaurant.camis)) ?? [], index, domain),
    );
  });
}

function renderViolationPatterns(restaurants, patterns) {
  elements.violationGrid.replaceChildren();
  const grouped = groupBy(patterns, "camis");

  restaurants.forEach((restaurant, index) => {
    const card = createElement("article", "violation-card");
    card.classList.add(`series-${index + 1}`);
    const heading = createElement("div", "violation-heading");
    heading.append(
      createElement("span", "column-marker", index + 1),
      createElement("h4", "", restaurant.dba || restaurant.camis),
    );
    card.append(heading);

    const restaurantPatterns = (grouped.get(String(restaurant.camis)) ?? []).slice(0, 5);
    if (restaurantPatterns.length === 0) {
      card.append(createElement("p", "pattern-empty", "No repeated violation codes found."));
    } else {
      const list = createElement("ol", "pattern-list");
      restaurantPatterns.forEach((pattern) => {
        const item = createElement("li");
        const top = createElement("div", "pattern-top");
        top.append(
          createElement("strong", "violation-code", pattern.violation_code),
          createElement(
            "span",
            "occurrence-count",
            `${formatNumber(pattern.inspection_occurrences, { integer: true })} inspections`,
          ),
        );
        item.append(
          top,
          createElement(
            "p",
            "",
            pattern.violation_description || "Description unavailable",
          ),
          createElement("small", "", `Last seen ${formatDate(pattern.last_seen_date)}`),
        );
        list.append(item);
      });
      card.append(list);
    }
    elements.violationGrid.append(card);
  });
}

function renderNeighborhoodContext(restaurants) {
  renderComparisonTable(elements.neighborhoodTable, restaurants, [
    { label: "NTA", render: (r) => r.nta_name || "Not matched" },
    { label: "Population", render: (r) => formatNumber(r.population, { integer: true }) },
    {
      label: "Restaurants per 1,000 residents",
      render: (r) => formatNumber(r.restaurants_per_1000_population),
    },
    { label: "Cuisine concentration (HHI)", render: (r) => formatNumber(r.cuisine_hhi) },
    { label: "NTA critical inspection rate", render: (r) => formatPercent(r.nta_critical_inspection_rate) },
    { label: "Outdoor dining penetration", render: (r) => formatPercent(r.outdoor_dining_penetration) },
    { label: "Poverty rate", render: (r) => formatPercent(r.poverty_rate) },
    { label: "Renter share", render: (r) => formatPercent(r.renter_share) },
    { label: "Public transit commute share", render: (r) => formatPercent(r.public_transit_share) },
    { label: "Walk commute share", render: (r) => formatPercent(r.walk_share) },
    { label: "Bachelor's degree or higher", render: (r) => formatPercent(r.bachelors_or_higher_share) },
  ]);
}

function restaurantLines(restaurant) {
  return [
    [restaurant.address, restaurant.zipcode].filter(Boolean).join(", "),
    restaurant.cuisine_description,
    restaurant.nta_name ? `Neighborhood: ${restaurant.nta_name}` : null,
  ];
}

function renderComparisonMap(restaurants) {
  comparisonMap ??= createMap(elements.comparisonMap, { ariaLabel: "Map of the compared restaurants" });
  const pins = restaurants.map((restaurant, index) => ({
    id: restaurant.camis,
    point: restaurantPoint(restaurant),
    color: SERIES_COLORS[index],
    label: index + 1,
    title: restaurant.dba || restaurant.camis,
    lines: [
      ...restaurantLines(restaurant),
      restaurant.latest_grade ? `Latest grade ${restaurant.latest_grade}` : null,
    ],
  }));
  comparisonMap.highlightNtas(restaurants.map((restaurant) => restaurant.nta_code));
  comparisonMap.setPins(pins, {
    maxZoom: 16,
    includeNtas: restaurants.map((restaurant) => restaurant.nta_code).filter(Boolean),
  });

  const side = elements.comparisonMapSide;
  side.replaceChildren();
  const list = createElement("ol", "map-side-list");
  restaurants.forEach((restaurant, index) => {
    const item = createElement("li", `series-${index + 1}`);
    const button = createElement("button", "map-side-item");
    button.type = "button";
    button.append(
      createElement("span", "column-marker", index + 1),
      createElement("strong", "", restaurant.dba || restaurant.camis),
      createElement("small", "", pins[index].point
        ? [restaurant.nta_name || "Neighborhood not matched", restaurant.boro].filter(Boolean).join(" · ")
        : "No geocoded location in the source record"),
    );
    button.disabled = !pins[index].point;
    button.addEventListener("click", () => comparisonMap.openPin(restaurant.camis));
    item.append(button);
    list.append(item);
  });
  side.append(list);

  const located = pins.filter((pin) => pin.point);
  if (located.length >= 2) {
    const distances = createElement("dl", "map-distances");
    distances.append(createElement("p", "map-side-heading", "Straight-line distance"));
    for (let a = 0; a < pins.length; a += 1) {
      for (let b = a + 1; b < pins.length; b += 1) {
        if (!pins[a].point || !pins[b].point) continue;
        const row = createElement("div");
        row.append(
          createElement("dt", "", `${a + 1} ↔ ${b + 1}`),
          createElement("dd", "", formatDistance(distanceMeters(pins[a].point, pins[b].point))),
        );
        distances.append(row);
      }
    }
    side.append(distances);
  }
  const sameNta = new Set(restaurants.map((restaurant) => restaurant.nta_code).filter(Boolean));
  if (sameNta.size === 1 && restaurants.length > 1) {
    side.append(createElement("p", "map-side-note", "All selected restaurants are in the same neighborhood, so the context table below compares like with like."));
  }
}

function renderComparisonCharts(restaurants) {
  const names = restaurants.map((restaurant) => restaurant.dba || restaurant.camis);
  const scoreMax = Math.max(
    35,
    ...restaurants.map((restaurant) => Number(restaurant.latest_scored_score ?? restaurant.latest_score) || 0),
    ...restaurants.map((restaurant) => Number(restaurant.recent_routine_mean_score) || 0),
  );
  elements.comparisonCharts.replaceChildren(buildMetricSmallMultiples({
    names,
    metrics: [
      {
        label: "Latest scored inspection",
        note: "Points; lower is better. A ≤ 13, C ≥ 28",
        values: restaurants.map((restaurant) => restaurant.latest_scored_score ?? restaurant.latest_score),
        format: (value) => formatNumber(value, { integer: true }),
        max: scoreMax,
        lowerIsBetter: true,
      },
      {
        label: "Recent routine average",
        note: "Up to three routine inspections; lower is better",
        values: restaurants.map((restaurant) => restaurant.recent_routine_mean_score),
        format: (value) => formatNumber(value),
        max: scoreMax,
        lowerIsBetter: true,
      },
      {
        label: "Critical inspection rate",
        note: "Share of inspection events with a critical violation",
        values: restaurants.map((restaurant) => restaurant.critical_inspection_rate),
        format: (value) => formatPercent(value),
        max: 1,
        lowerIsBetter: true,
      },
      {
        label: "Grade A share",
        note: "Valid A, B or C grades that were A",
        values: restaurants.map((restaurant) => restaurant.grade_a_share),
        format: (value) => formatPercent(value),
        max: 1,
      },
      {
        label: "Neighborhood restaurant density",
        note: "Restaurants per 1,000 residents in the NTA; context only",
        values: restaurants.map((restaurant) => restaurant.restaurants_per_1000_population),
        format: (value) => formatNumber(value),
        compare: false,
      },
      {
        label: "Neighborhood critical rate",
        note: "All restaurants in the NTA; context only",
        values: restaurants.map((restaurant) => restaurant.nta_critical_inspection_rate),
        format: (value) => formatPercent(value),
        max: 1,
        compare: false,
      },
    ],
  }));
}

function renderTakeaways(restaurants) {
  const { takeaways, cautions } = buildComparisonTakeaways(restaurants);
  elements.takeaways.replaceChildren();
  if (takeaways.length === 0 && cautions.length === 0) {
    elements.takeaways.hidden = true;
    return;
  }
  elements.takeaways.hidden = false;
  elements.takeaways.append(createElement("h3", "takeaways-title", "At a glance"));
  const list = createElement("ul", "takeaway-list");
  takeaways.forEach((text) => list.append(createElement("li", "", text)));
  elements.takeaways.append(list);
  if (cautions.length > 0) {
    const caution = createElement("div", "takeaway-cautions");
    caution.append(createElement("strong", "", "Read with care"));
    const cautionList = createElement("ul");
    cautions.forEach((text) => cautionList.append(createElement("li", "", text)));
    caution.append(cautionList);
    elements.takeaways.append(caution);
  }
}

function renderDataVersion(version, target = elements.dataVersion) {
  if (!version) {
    target.textContent = "Data version unavailable";
    return;
  }
  rememberInspectionVersion(version);
  const fresh = freshnessSummary(version);
  // [label, shown text, copy value (full ID) or null]
  const items = [
    ["Data as of", fresh.dataAsOfText, null],
    ["Inspection update", fresh.update, version.snapshot_id],
    version.enrichment_id ? ["Neighborhood data", fresh.neighborhoodUpdate, version.enrichment_id] : null,
  ].filter(Boolean);
  target.replaceChildren(
    ...items.map(([label, value, copyValue]) => {
      const item = createElement("span", "prov-item");
      const valueElement = copyValue
        ? createElement("button", "prov-value prov-copy", value)
        : createElement("span", `prov-value prov-age is-${fresh.level}`, value);
      if (copyValue) {
        valueElement.type = "button";
        valueElement.dataset.copyValue = String(copyValue);
        valueElement.title = `${label} ID ${copyValue}. Click to copy.`;
        valueElement.setAttribute("aria-label", `Copy ${label.toLowerCase()} ID ${copyValue}`);
      } else {
        valueElement.title = FRESHNESS_HINT[fresh.level];
      }
      item.append(createElement("span", "prov-label", label), valueElement);
      return item;
    }),
  );
}

function renderComparison(body) {
  const restaurants = body.restaurants ?? [];
  renderDataVersion(body.dataVersion);
  renderTakeaways(restaurants);
  renderRestaurantCards(restaurants);
  restaurants.forEach((restaurant) => locations.remember(restaurant));
  renderComparisonCharts(restaurants);
  renderCoreMetrics(restaurants);
  renderTrends(restaurants, body.inspections ?? []);
  renderViolationPatterns(restaurants, body.violationPatterns ?? []);
  renderNeighborhoodContext(restaurants);
  elements.announcement.textContent = `Comparison loaded for ${restaurants.length} restaurants.`;
  elements.errorPanel.hidden = true;
  state.hasComparisonResults = true;
  state.lastComparedNames = restaurants.map((restaurant) => restaurant.dba || restaurant.camis);
  // A deep link starts with CAMIS-only placeholders; swap in the full records.
  state.selected = state.selected.map(
    (selected) => restaurants.find((restaurant) => String(restaurant.camis) === String(selected.camis)) ?? selected,
  );
  restaurants.forEach(recordRecentRestaurant);
  renderSelectedRestaurants();
  syncUrl("comparison");
  elements.results.hidden = false;
  renderComparisonMap(restaurants);
  elements.results.scrollIntoView({ behavior: "smooth", block: "start" });
  elements.resultsTitle.focus({ preventScroll: true });
}

function showError(message) {
  elements.errorMessage.textContent = message || "Unexpected error.";
  elements.errorPanel.hidden = false;
  elements.results.hidden = true;
  elements.errorPanel.scrollIntoView({ behavior: "smooth", block: "center" });
}

async function compareSelected() {
  if (state.selected.length < 2 || state.selected.length > 4) return;
  if (!functionUrl) {
    showError("The frontend is missing its Supabase project URL.");
    return;
  }

  state.lastComparedIds = state.selected.map((restaurant) => restaurant.camis);
  setBusy(elements.compareButton, true, "Loading comparison…");
  setCanvasBusy(elements.results, true);
  elements.pickerMessage.textContent = "Combining inspection and neighborhood metrics…";

  try {
    const url = new URL(functionUrl);
    url.searchParams.set("action", "compare");
    url.searchParams.set("camis", state.lastComparedIds.join(","));
    const body = await requestJson(url);
    elements.pickerMessage.textContent = "";
    renderComparison(body);
  } catch (error) {
    elements.pickerMessage.textContent = "";
    showError(error.message || "Comparison failed.");
  } finally {
    setBusy(elements.compareButton, false, "Compare selected restaurants");
    setCanvasBusy(elements.results, false);
  }
}

elements.compareButton.addEventListener("click", compareSelected);
elements.retryButton.addEventListener("click", compareSelected);
elements.changeSelection.addEventListener("click", () => {
  elements.pickerPanel.scrollIntoView({ behavior: "smooth", block: "start" });
  elements.search.focus({ preventScroll: true });
});

function switchTool(tool) {
  const showComparison = tool === "comparison";
  const showRisk = tool === "risk";
  const showReport = tool === "report";
  const showOutdoor = tool === "outdoor";
  elements.comparisonTool.hidden = !showComparison;
  elements.results.hidden = !showComparison || !state.hasComparisonResults;
  elements.errorPanel.hidden = true;
  elements.riskTool.hidden = !showRisk;
  elements.reportTool.hidden = !showReport;
  elements.outdoorTool.hidden = !showOutdoor;
  elements.toolTabs.forEach((tab) => {
    const active = tab.dataset.tool === tool;
    tab.classList.toggle("is-active", active);
    tab.setAttribute("aria-pressed", String(active));
  });
  syncUrl(tool);
  if (showRisk) elements.riskSearch.focus({ preventScroll: true });
  else if (showReport) reportGenerator.focus();
  else if (showOutdoor) {
    outdoorAnalyzer.focus();
    outdoorAnalyzer.activate();
  }
  else elements.search.focus({ preventScroll: true });
}

function selectRiskRestaurant(restaurant) {
  riskState.selected = restaurant;
  elements.riskPickerMessage.textContent = "";
  renderRiskSelection();
  elements.riskButton.focus();
}

function updateRiskStale() {
  const resultsShown = !elements.riskResults.hidden;
  const stale = resultsShown
    && riskState.lastAnalyzedId !== null
    && String(riskState.selected?.camis ?? "") !== String(riskState.lastAnalyzedId);
  elements.riskStale.hidden = !stale;
  elements.riskResults.classList.toggle("is-stale", stale);
  if (!stale) return;
  elements.riskStaleText.textContent = `Your selection changed. This profile still shows ${riskState.lastAnalyzedName}.`;
  elements.riskStaleButton.hidden = !riskState.selected;
}

function renderRiskSelection() {
  elements.riskSelected.replaceChildren();
  elements.riskButton.disabled = !riskState.selected;
  updateRiskStale();
  if (!riskState.selected) {
    elements.riskSelected.append(
      createElement("p", "selection-placeholder", "Select one restaurant to calculate its profile."),
    );
    return;
  }

  const restaurant = riskState.selected;
  const chip = createElement("div", "selected-chip risk-selected-chip series-1");
  const order = createElement("span", "selected-order", "1");
  const copy = createElement("span", "selected-copy");
  copy.append(
    createElement("strong", "", restaurant.dba || "Unnamed restaurant"),
    createElement(
      "small",
      "",
      [restaurant.boro, restaurant.cuisine_description, `CAMIS ${restaurant.camis}`]
        .filter(Boolean)
        .join(" · "),
    ),
  );
  const remove = createElement("button", "remove-selection", "×");
  remove.type = "button";
  remove.setAttribute("aria-label", `Remove ${restaurant.dba || restaurant.camis}`);
  remove.addEventListener("click", () => {
    riskState.selected = null;
    renderRiskSelection();
    elements.riskSearch.focus();
  });
  chip.append(order, copy, remove);
  elements.riskSelected.append(chip);
}

function setRiskBusy(busy) {
  elements.riskButton.disabled = busy || !riskState.selected;
  elements.riskButton.classList.toggle("is-loading", busy);
  elements.riskButton.firstChild.textContent = busy
    ? "Analyzing evidence…"
    : "Analyze inspection risk";
}

function renderRiskComposition(components, profile) {
  elements.riskComposition.replaceChildren();
  if (components.length === 0) return;
  const bar = createElement("div", "composition-bar");
  const legend = createElement("ol", "composition-legend");
  components.forEach((component, index) => {
    const max = Number(component.maxPoints) || 0;
    const points = component.available ? Number(component.points) || 0 : 0;
    const slot = createElement(
      "span",
      `composition-slot slot-${index + 1}${component.available ? "" : " is-unavailable"}`,
    );
    slot.style.setProperty("--weight", String(max));
    const fill = createElement("span", "composition-fill");
    fill.style.setProperty("--fill", String(max > 0 ? Math.min(100, (points / max) * 100) : 0));
    slot.append(fill);
    bar.append(slot);

    const item = createElement("li", `slot-${index + 1}${component.available ? "" : " is-unavailable"}`);
    item.style.setProperty("--weight", String(max));
    item.append(
      createElement("span", "composition-label", component.label),
      createElement(
        "span",
        "composition-points",
        component.available ? `${formatNumber(component.points)} of ${max}` : `— of ${max}`,
      ),
    );
    legend.append(item);
  });
  const weight = Number(profile.available_weight);
  const caption = createElement(
    "p",
    "composition-caption",
    Number.isFinite(weight) && weight < 100
      ? `Each block is one component, sized by its maximum points and filled by what this restaurant earned. Hatched blocks lacked evidence, so the score is rescaled over the remaining ${weight} points.`
      : "Each block is one component, sized by its maximum points and filled by what this restaurant earned. Earned points add up to the raw score.",
  );
  elements.riskComposition.append(bar, legend, caption);
}

function renderRiskComponents(components, profile) {
  elements.riskComponents.replaceChildren();
  renderRiskComposition(components, profile);
  const ranked = rankRiskDrivers(components);
  const ordered = [
    ...ranked,
    ...components.filter((component) => !ranked.some((driver) => driver.id === component.id)),
  ];
  ordered.forEach((component, index) => {
    const isDriver = component.available && index < 2 && isMainDriver(component);
    const card = createElement(
      "article",
      ["risk-component", component.available ? "" : "is-unavailable", isDriver ? "is-driver" : ""]
        .filter(Boolean)
        .join(" "),
    );
    const heading = createElement("div", "risk-component-heading");
    heading.append(
      createElement("h4", "", component.label),
      createElement(
        "strong",
        "risk-component-points",
        component.available
          ? `${formatNumber(component.points)} / ${component.maxPoints}`
          : "Not enough data",
      ),
    );
    if (isDriver) heading.prepend(createElement("span", "driver-tag", "Main driver"));
    const track = createElement("progress", "risk-component-track");
    track.max = component.maxPoints;
    track.value = component.available && Number.isFinite(Number(component.points))
      ? Number(component.points)
      : 0;
    track.setAttribute(
      "aria-label",
      component.available
        ? `${component.label}: ${component.points} of ${component.maxPoints} points`
        : `${component.label}: evidence unavailable`,
    );
    card.append(
      heading,
      createElement("p", "risk-observed", formatRiskObserved(component.id, profile)),
      track,
      createElement("p", "risk-rule", component.description),
    );
    elements.riskComponents.append(card);
  });
}

function renderRiskContext(profile) {
  elements.riskContext.replaceChildren();
  const peerCount = Number(profile.peer_restaurant_count);
  const change = Number(profile.routine_score_change);
  const rows = [
    ["Latest inspection (any type)", `${formatDate(profile.latest_inspection_date)} · ${profile.latest_inspection_type || "Type unavailable"}`],
    ["Days since latest inspection", `${formatDays(profile.days_since_last_inspection)} · not scored`],
    [
      "Change between last two routine inspections",
      Number.isFinite(change) && profile.routine_score_change !== null
        ? `${change > 0 ? "+" : ""}${change} points · not scored (no back-test signal)`
        : "Fewer than two routine inspections",
    ],
    [
      "Same cuisine in this neighborhood",
      peerCount >= 5 && profile.peer_routine_mean_score !== null
        ? `Peer routine average ${formatNumber(profile.peer_routine_mean_score)}; ${formatPercent(profile.peer_share_with_better_average, 0)} of ${peerCount} peers have a better average`
        : "Fewer than five comparable peers",
    ],
    ["Critical inspection rate", `${formatPercent(profile.critical_inspection_rate)} · context only`],
    ["Neighborhood", profile.nta_name || "Not matched"],
    ["Available evidence weight", `${profile.available_weight ?? 0} of 100`],
    ["Methodology", profile.methodology_version || "Unavailable"],
  ];
  rows.forEach(([label, value]) => {
    const row = createElement("div");
    row.append(createElement("dt", "", label), createElement("dd", "", value));
    elements.riskContext.append(row);
  });
}

function renderRiskPatterns(patterns) {
  elements.riskPatterns.replaceChildren();
  if (patterns.length === 0) {
    elements.riskPatterns.append(
      createElement("p", "pattern-empty risk-pattern-empty", "No repeated violation codes found."),
    );
    return;
  }
  const list = createElement("ol", "risk-pattern-list");
  patterns.forEach((pattern) => {
    const item = createElement("li");
    const top = createElement("div", "pattern-top");
    top.append(
      createElement("strong", "violation-code", pattern.violation_code),
      createElement("span", "occurrence-count", `${pattern.inspection_occurrences} inspections`),
    );
    item.append(
      top,
      createElement("p", "", pattern.violation_description || "Description unavailable"),
      createElement("small", "", `Last seen ${formatDate(pattern.last_seen_date)}`),
    );
    list.append(item);
  });
  elements.riskPatterns.append(list);
}

// The XGBoost model is the members-only second risk model. Signed-out visitors get the sign-in
// card; signed-in users (or everyone, when the site has no sign-in) get the model, asked
// separately with the user's token so the public risk answer stays cacheable.
async function loadRiskModel(camis, legacyModel) {
  const lock = elements.riskModelLock;
  if (!membersUnlocked(auth)) {
    if (lock) lock.hidden = false;
    return;
  }
  if (lock) lock.hidden = true;
  const headers = auth.configured ? await auth.authHeaders() : {};
  if (!headers) {
    // The session ended while the page was open.
    if (lock) lock.hidden = false;
    return;
  }
  let model = null;
  try {
    const url = new URL(functionUrl);
    url.searchParams.set("action", "risk_model");
    url.searchParams.set("camis", camis);
    const body = await requestJson(url, { headers: { Accept: "application/json", ...headers } });
    model = body?.riskModel ?? null;
  } catch (error) {
    // A data service from before the split still sends the model with the risk answer.
    model = /unknown action/i.test(error?.message ?? "") ? legacyModel : null;
  }
  if (String(riskState.lastAnalyzedId) !== String(camis)) return;
  renderRiskModel(model);
}

// The model layer is optional: hidden when it is not deployed, explained when the model has
// no score for this restaurant.
function renderRiskModel(model) {
  const section = elements.riskModelSection;
  if (!section) return;
  if (!model || !model.available) {
    section.hidden = true;
    return;
  }
  section.hidden = false;
  const score = model.score;
  elements.riskModelRaises.replaceChildren();
  elements.riskModelLowers.replaceChildren();
  if (!score) {
    elements.riskModelProbability.textContent = "—";
    elements.riskModelHeadline.textContent = "The model has no estimate for this restaurant: it needs at least one earlier scored inspection.";
    elements.riskModelEvidence.textContent = "";
    elements.riskModelValidation.textContent = "";
    return;
  }
  elements.riskModelProbability.textContent = formatProbability(score.probability);
  elements.riskModelHeadline.textContent = modelHeadline(score);
  elements.riskModelEvidence.textContent = modelEvidenceNote(score);
  const { raises, lowers } = splitDrivers(score.drivers);
  const strongest = Math.max(0, ...[...raises, ...lowers].map((driver) => Math.abs(Number(driver.shap))));
  const fill = (list, drivers) => {
    if (drivers.length === 0) {
      list.append(createElement("li", "risk-model-driver is-empty", "No strong driver in this direction."));
      return;
    }
    drivers.forEach((driver) => {
      const item = createElement("li", "risk-model-driver");
      const text = createElement("div", "risk-model-driver-text");
      text.append(
        createElement("span", "risk-model-driver-label", modelFeatureLabel(driver.feature)),
        createElement("span", "risk-model-driver-value", formatModelValue(driver.feature, driver.value)),
      );
      const bar = createElement("span", "risk-model-driver-bar");
      bar.style.setProperty("--width", `${driverWidth(driver.shap, strongest)}%`);
      bar.setAttribute("aria-hidden", "true");
      item.append(text, bar);
      list.append(item);
    });
  };
  fill(elements.riskModelRaises, raises);
  fill(elements.riskModelLowers, lowers);
  const auc = Number(score.test_auc);
  const v2 = Number(score.v2_test_auc);
  elements.riskModelValidation.textContent = Number.isFinite(auc) && Number.isFinite(v2)
    ? `Checked on 2026 inspections it never saw: AUC ${auc.toFixed(2)}, against ${v2.toFixed(2)} for the triage score on the same inspections. Use it to order reviews, not as a finding about this restaurant.`
    : "Use it to order reviews, not as a finding about this restaurant.";
}

function renderRiskWhy(components, profile, version) {
  if (!elements.riskWhy) return;
  const why = riskWhy(components, profile);
  elements.riskWhyDrivers.replaceChildren(
    ...(why.drivers.length
      ? why.drivers.map((driver) => {
        const item = createElement("li");
        item.append(
          createElement("span", "", driver.label),
          createElement("span", "why-points", `${formatNumber(driver.points)} of ${driver.maxPoints} points`),
        );
        return item;
      })
      : [createElement("li", "", "No part added points: the recent record is clean.")]),
  );
  const fresh = version ? freshnessSummary(version) : null;
  elements.riskWhyDate.textContent = fresh ? fresh.dataAsOf : "—";
  if (fresh) elements.riskWhyDate.title = FRESHNESS_HINT[fresh.level];
  elements.riskWhyMethod.textContent = why.method;
  elements.riskWhy.hidden = false;
}

function renderRiskProfile(body) {
  const profile = body.profile;
  const hasScore = profile.risk_score !== null
    && profile.risk_score !== undefined
    && Number.isFinite(Number(profile.risk_score));
  const score = hasScore ? Number(profile.risk_score) : 0;
  const band = formatRiskBand(profile.risk_band);
  const tone = riskTone(profile.risk_band);

  renderDataVersion(body.dataVersion, elements.riskDataVersion);
  elements.riskScoreValue.textContent = hasScore ? String(score) : "—";
  elements.riskScoreRing.style.setProperty("--score", String(hasScore ? Math.max(0, Math.min(100, score)) : 0));
  elements.riskScoreRing.dataset.state = hasScore ? tone : "empty";
  elements.riskScoreRing.setAttribute("aria-label", hasScore ? `Risk score ${score} out of 100` : "Risk score unavailable");
  elements.riskBand.className = `risk-band ${tone}`;
  elements.riskBand.textContent = ["unavailable", "insufficient_evidence"].includes(profile.risk_band)
    ? band
    : `${band} band`;
  elements.riskRestaurantName.textContent = profile.dba || "Unnamed restaurant";
  elements.riskRestaurantDetail.textContent = [
    profile.cuisine_description,
    profile.address,
    profile.boro,
    profile.zipcode,
    `CAMIS ${profile.camis}`,
  ].filter(Boolean).join(" · ");
  const verdict = buildRiskVerdict(profile, body.components ?? []);
  elements.riskVerdict.replaceChildren(
    ...verdict.lines.map((line, index) => createElement(index === 0 ? "strong" : "span", "", line)),
  );
  renderRiskWhy(body.components ?? [], profile, body.dataVersion);
  renderRiskComponents(body.components ?? [], profile);
  renderRiskMap(profile).catch(() => {});
  renderRiskContext(profile);
  renderRiskPatterns(body.violationPatterns ?? []);
  neighborhoodTriage?.renderComplaints(body.complaints311 ?? null);
  renderRiskModel(null);
  loadRiskModel(profile.camis ?? riskState.lastAnalyzedId, body.riskModel ?? null);
  elements.riskErrorPanel.hidden = true;
  elements.riskResults.hidden = false;
  elements.riskAnnouncement.textContent = `Risk profile loaded for ${profile.dba || profile.camis}: score ${hasScore ? score : "unavailable"}.`;
  riskState.lastAnalyzedName = profile.dba || profile.camis;
  if (riskState.selected && String(riskState.selected.camis) === String(profile.camis)) {
    riskState.selected = { ...riskState.selected, ...pickRestaurantFields(profile) };
  }
  recordRecentRestaurant(profile);
  renderRiskSelection();
  syncUrl("risk");
  elements.riskResults.scrollIntoView({ behavior: "smooth", block: "start" });
  elements.riskResultsTitle.focus({ preventScroll: true });
}

async function renderRiskMap(profile) {
  riskMap ??= createMap(elements.riskMap, { ariaLabel: "Restaurant location" });
  riskMap.setPins([], { fit: false });
  riskMap.highlightNtas([profile.nta_code], { fit: Boolean(profile.nta_code) });
  elements.riskMapNote.textContent = "Locating the restaurant…";
  const camis = String(profile.camis);
  const points = await locations.lookup([camis]);
  if (String(riskState.lastAnalyzedId) !== camis) return;
  const point = points.get(camis) ?? null;
  const tone = riskTone(profile.risk_band);
  riskMap.setPins([{
    id: camis,
    point,
    color: TONE_COLORS[tone] ?? TONE_COLORS.neutral,
    label: Number.isFinite(Number(profile.risk_score)) && profile.risk_score !== null ? String(profile.risk_score) : "–",
    title: profile.dba || camis,
    lines: [
      ...restaurantLines(profile),
      `${formatRiskBand(profile.risk_band)} · score ${profile.risk_score ?? "unavailable"}`,
    ],
  }], { maxZoom: 15, includeNtas: profile.nta_code ? [profile.nta_code] : [] });
  elements.riskMapNote.textContent = point
    ? `${[profile.address, profile.boro].filter(Boolean).join(", ")}${profile.nta_name ? ` · ${profile.nta_name} outlined` : ""}. The number on the pin is the triage score.`
    : profile.nta_code
      ? "This record has no geocoded point, so only its neighborhood is outlined."
      : "This record has no geocoded point or matched neighborhood.";
}

function showRiskError(message) {
  elements.riskErrorMessage.textContent = message || "Unexpected error.";
  elements.riskErrorPanel.hidden = false;
  elements.riskResults.hidden = true;
  elements.riskErrorPanel.scrollIntoView({ behavior: "smooth", block: "center" });
}

async function analyzeRisk() {
  if (!riskState.selected || !functionUrl) {
    if (!functionUrl) showRiskError("The frontend is missing its Supabase project URL.");
    return;
  }
  riskState.lastAnalyzedId = riskState.selected.camis;
  setRiskBusy(true);
  setCanvasBusy(elements.riskResults, true);
  elements.riskPickerMessage.textContent = "Applying four back-tested components to the available evidence…";
  try {
    const url = new URL(functionUrl);
    url.searchParams.set("action", "risk");
    url.searchParams.set("camis", riskState.lastAnalyzedId);
    const body = await requestJson(url);
    renderRiskProfile(body);
    elements.riskPickerMessage.textContent = "";
  } catch (error) {
    showRiskError(error.message || "Risk analysis failed.");
    elements.riskPickerMessage.textContent = "";
  } finally {
    setRiskBusy(false);
    setCanvasBusy(elements.riskResults, false);
  }
}

function pickRestaurantFields(record) {
  return {
    camis: record.camis,
    dba: record.dba,
    boro: record.boro,
    zipcode: record.zipcode,
    cuisine_description: record.cuisine_description,
  };
}

function setCanvasBusy(resultsElement, busy) {
  const canvas = resultsElement.closest(".canvas");
  if (busy) canvas.setAttribute("aria-busy", "true");
  else canvas.removeAttribute("aria-busy");
}

/** Keep the address bar a shareable link to what is on screen. */
function syncUrl(tool) {
  const locationUrl = new URL(window.location.href);
  locationUrl.searchParams.set("tool", tool);
  const camis = tool === "comparison" && state.hasComparisonResults
    ? state.lastComparedIds.join(",")
    : tool === "risk" && !elements.riskResults.hidden && riskState.lastAnalyzedId
      ? String(riskState.lastAnalyzedId)
      : "";
  if (camis) locationUrl.searchParams.set("camis", camis);
  else locationUrl.searchParams.delete("camis");
  window.history.replaceState({}, "", locationUrl);
}

let toastTimer = null;
function showToast(message) {
  window.clearTimeout(toastTimer);
  elements.toast.textContent = message;
  elements.toast.classList.add("is-visible");
  toastTimer = window.setTimeout(() => elements.toast.classList.remove("is-visible"), 2400);
}

async function copyText(text, confirmation) {
  try {
    await navigator.clipboard.writeText(text);
    showToast(confirmation);
  } catch {
    showToast("Copy failed. Select the text and copy it manually.");
  }
}

function currentTool() {
  return elements.toolTabs.find((tab) => tab.classList.contains("is-active"))?.dataset.tool ?? "comparison";
}

function isTyping(target) {
  return target instanceof HTMLElement
    && (target.isContentEditable || ["INPUT", "TEXTAREA", "SELECT"].includes(target.tagName));
}

/** Highlight the hovered restaurant's column so values can be read down a table. */
function enableColumnHover(table) {
  table.addEventListener("mouseover", (event) => {
    const cell = event.target.closest("td, th");
    if (!cell || !table.contains(cell)) return;
    const column = cell.cellIndex;
    if (table.dataset.hoverColumn === String(column)) return;
    table.querySelectorAll(".is-column-hover").forEach((node) => node.classList.remove("is-column-hover"));
    table.dataset.hoverColumn = String(column);
    if (column < 1) return;
    [...table.rows].forEach((row) => row.cells[column]?.classList.add("is-column-hover"));
  });
  table.addEventListener("mouseleave", () => {
    delete table.dataset.hoverColumn;
    table.querySelectorAll(".is-column-hover").forEach((node) => node.classList.remove("is-column-hover"));
  });
}

reportGenerator = initReportGenerator({ functionUrl, requestJson, createElement });
outdoorAnalyzer = initOutdoorAnalyzer({ functionUrl, requestJson, createElement, locations });
neighborhoodTriage = initNeighborhoodTriage({
  functionUrl,
  requestJson,
  createElement,
  renderDataVersion,
  locations,
  onAnalyze: (restaurant) => {
    riskState.selected = restaurant;
    renderRiskSelection();
    analyzeRisk();
  },
});

elements.toolTabs.forEach((tab) => {
  tab.addEventListener("click", () => switchTool(tab.dataset.tool));
});
elements.riskButton.addEventListener("click", analyzeRisk);
elements.riskRetryButton.addEventListener("click", analyzeRisk);
elements.riskChangeSelection.addEventListener("click", () => {
  elements.riskSearch.scrollIntoView({ behavior: "smooth", block: "center" });
  elements.riskSearch.focus({ preventScroll: true });
});
const comparisonSearch = attachRestaurantSearch({
  input: elements.search,
  results: elements.searchResults,
  spinner: elements.searchSpinner,
  functionUrl,
  requestJson,
  createElement,
  isExcluded: (restaurant) => state.selected.some((selected) => selected.camis === restaurant.camis),
  onSelect: selectRestaurant,
  onMissingUrl: () => showError("The frontend is missing its Supabase project URL."),
});
attachRestaurantSearch({
  input: elements.riskSearch,
  results: elements.riskSearchResults,
  spinner: elements.riskSearchSpinner,
  functionUrl,
  requestJson,
  createElement,
  isExcluded: (restaurant) => restaurant.camis === riskState.selected?.camis,
  onSelect: selectRiskRestaurant,
  onMissingUrl: () => showRiskError("The frontend is missing its Supabase project URL."),
});

elements.comparisonStaleButton.addEventListener("click", compareSelected);
elements.riskStaleButton.addEventListener("click", analyzeRisk);
elements.copyLinkButtons.forEach((button) => {
  button.addEventListener("click", () => copyText(window.location.href, "Link copied. It reopens this exact result."));
});
document.addEventListener("click", (event) => {
  const copy = event.target.closest("[data-copy-value]");
  if (copy) copyText(copy.dataset.copyValue, `Copied ${copy.dataset.copyValue}`);
});
[elements.metricsTable, elements.neighborhoodTable].forEach(enableColumnHover);

// "/" jumps to the search box of the tool on screen.
document.addEventListener("keydown", (event) => {
  if (event.key !== "/" || event.metaKey || event.ctrlKey || event.altKey || isTyping(event.target)) return;
  const target = {
    comparison: elements.search,
    risk: elements.riskSearch,
    report: document.querySelector("#report-search"),
    outdoor: document.querySelector("#outdoor-query"),
  }[currentTool()];
  if (!target) return;
  event.preventDefault();
  target.focus();
});

renderSelectedRestaurants();
renderRiskSelection();
comparisonSearch.close();

enhanceTerms();

const params = new URLSearchParams(window.location.search);
const requestedTool = params.get("tool");
if (["comparison", "risk", "report", "outdoor"].includes(requestedTool)) {
  switchTool(requestedTool);
}

// Shared links: ?tool=comparison&camis=a,b reruns the comparison,
// ?tool=risk&camis=a reruns the risk profile.
const linkedCamis = parseCamisList(params.get("camis"), 4);
if ((requestedTool ?? "comparison") === "comparison" && linkedCamis.length >= 2) {
  state.selected = linkedCamis.map((camis) => ({ camis, dba: `CAMIS ${camis}` }));
  renderSelectedRestaurants();
  compareSelected();
} else if (requestedTool === "risk" && linkedCamis.length >= 1) {
  riskState.selected = { camis: linkedCamis[0], dba: `CAMIS ${linkedCamis[0]}` };
  renderRiskSelection();
  analyzeRisk();
}
