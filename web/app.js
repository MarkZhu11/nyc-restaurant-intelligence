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
} from "./lib/metrics.mjs";

const config = window.APP_CONFIG ?? {};
const functionUrl = config.SUPABASE_URL
  ? `${String(config.SUPABASE_URL).replace(/\/$/, "")}/functions/v1/restaurant-comparison`
  : "";

const elements = {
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
  metricsTable: document.querySelector("#metrics-table"),
  trendGrid: document.querySelector("#trend-grid"),
  violationGrid: document.querySelector("#violation-grid"),
  neighborhoodTable: document.querySelector("#neighborhood-table"),
  changeSelection: document.querySelector("#change-selection"),
  announcement: document.querySelector("#result-announcement"),
  errorPanel: document.querySelector("#error-panel"),
  errorMessage: document.querySelector("#error-message"),
  retryButton: document.querySelector("#retry-button"),
};

const state = {
  selected: [],
  searchTimer: null,
  searchController: null,
  lastComparedIds: [],
};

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

function closeSearchResults() {
  elements.searchResults.hidden = true;
  elements.search.setAttribute("aria-expanded", "false");
}

function renderSearchResults(restaurants) {
  elements.searchResults.replaceChildren();
  const available = restaurants.filter(
    (restaurant) => !state.selected.some((selected) => selected.camis === restaurant.camis),
  );

  if (available.length === 0) {
    elements.searchResults.append(
      createElement("p", "search-empty", "No matching restaurants found in the current snapshot."),
    );
  } else {
    available.forEach((restaurant) => {
      const button = createElement("button", "search-result");
      button.type = "button";
      button.setAttribute("role", "option");
      button.dataset.camis = restaurant.camis;

      const primary = createElement("span", "result-primary");
      primary.append(
        createElement("strong", "", restaurant.dba || "Unnamed restaurant"),
        createElement("span", "result-grade", restaurant.boro || "NYC"),
      );

      const detail = [
        restaurant.cuisine_description,
        restaurant.boro,
        restaurant.zipcode,
        `CAMIS ${restaurant.camis}`,
      ].filter(Boolean).join(" · ");
      button.append(primary, createElement("span", "result-detail", detail));
      button.addEventListener("click", () => selectRestaurant(restaurant));
      elements.searchResults.append(button);
    });
  }

  elements.searchResults.hidden = false;
  elements.search.setAttribute("aria-expanded", "true");
}

async function runSearch() {
  const query = elements.search.value.trim();
  if (query.length < 2) {
    closeSearchResults();
    return;
  }

  if (!functionUrl) {
    showError("The frontend is missing its Supabase project URL.");
    return;
  }

  state.searchController?.abort();
  state.searchController = new AbortController();
  elements.searchSpinner.hidden = false;

  try {
    const url = new URL(functionUrl);
    url.searchParams.set("action", "search");
    url.searchParams.set("q", query);
    url.searchParams.set("limit", "12");
    const body = await requestJson(url, { signal: state.searchController.signal });
    renderSearchResults(body.restaurants ?? []);
  } catch (error) {
    if (error.name !== "AbortError") {
      elements.searchResults.replaceChildren(
        createElement("p", "search-empty", error.message || "Search failed."),
      );
      elements.searchResults.hidden = false;
    }
  } finally {
    elements.searchSpinner.hidden = true;
  }
}

function selectRestaurant(restaurant) {
  if (state.selected.length >= 4) {
    elements.pickerMessage.textContent = "Remove a restaurant before selecting another.";
    return;
  }
  if (state.selected.some((selected) => selected.camis === restaurant.camis)) return;

  state.selected.push(restaurant);
  elements.search.value = "";
  elements.pickerMessage.textContent = "";
  closeSearchResults();
  renderSelectedRestaurants();
  elements.search.focus();
}

function removeRestaurant(camis) {
  state.selected = state.selected.filter((restaurant) => restaurant.camis !== camis);
  renderSelectedRestaurants();
}

function renderSelectedRestaurants() {
  elements.selected.replaceChildren();
  elements.selectionCount.textContent = `${state.selected.length} of 4 selected`;
  elements.compareButton.disabled = state.selected.length < 2;

  if (state.selected.length === 0) {
    elements.selected.append(
      createElement("p", "selection-placeholder", "Select at least two restaurants to begin."),
    );
    return;
  }

  state.selected.forEach((restaurant, index) => {
    const chip = createElement("div", "selected-chip");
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
    card.style.setProperty("--series-color", `var(--series-${index + 1})`);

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
    const scoreValue = metricBadge(
      formatNumber(restaurant.latest_score, { integer: true }),
      scoreTone(restaurant.latest_score),
    );
    scoreValue.classList.add("score-value");
    const scoreCopy = createElement("span", "score-copy");
    scoreCopy.append(
      createElement("strong", "", "Latest inspection score"),
      createElement("small", "", formatDate(restaurant.latest_inspection_date)),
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
    heading.style.setProperty("--series-color", `var(--series-${index + 1})`);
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

    restaurants.forEach((restaurant) => {
      const cell = createElement("td");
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
      label: "Latest score",
      help: "Lower is better",
      render: (r) => metricBadge(
        formatNumber(r.latest_score, { integer: true }),
        scoreTone(r.latest_score),
      ),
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
      help: "Events with ≥1 critical violation / all events",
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
      render: (r) => formatPercent(r.grade_a_share),
    },
    {
      label: "Outdoor dining match",
      render: (r) => formatOutdoorStatus(r.outdoor_dining_status),
    },
    {
      label: "Same cuisine + NTA peer group",
      help: "Descriptive sample size, not a causal benchmark",
      render: (r) => formatNumber(r.peer_group_size, { integer: true }),
    },
  ]);
}

function svgElement(tag, attributes = {}) {
  const element = document.createElementNS("http://www.w3.org/2000/svg", tag);
  Object.entries(attributes).forEach(([name, value]) => element.setAttribute(name, String(value)));
  return element;
}

function renderTrendChart(restaurant, rows, index) {
  const card = createElement("article", "trend-card");
  card.style.setProperty("--series-color", `var(--series-${index + 1})`);
  const heading = createElement("div", "trend-card-heading");
  heading.append(
    createElement("span", "column-marker", index + 1),
    createElement("h4", "", restaurant.dba || restaurant.camis),
  );
  card.append(heading);

  const geometry = buildTrendGeometry(rows, 360, 190, 34);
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

  [34, 95, 156].forEach((y) => {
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
  restaurants.forEach((restaurant, index) => {
    elements.trendGrid.append(
      renderTrendChart(restaurant, grouped.get(String(restaurant.camis)) ?? [], index),
    );
  });
}

function renderViolationPatterns(restaurants, patterns) {
  elements.violationGrid.replaceChildren();
  const grouped = groupBy(patterns, "camis");

  restaurants.forEach((restaurant, index) => {
    const card = createElement("article", "violation-card");
    card.style.setProperty("--series-color", `var(--series-${index + 1})`);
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

function renderDataVersion(version) {
  if (!version) {
    elements.dataVersion.textContent = "Data version unavailable";
    return;
  }
  elements.dataVersion.textContent = [
    `Data as of ${formatDate(version.data_as_of_date)}`,
    `Core ${version.snapshot_id}`,
    version.enrichment_id ? `Enrichment ${version.enrichment_id}` : null,
  ].filter(Boolean).join(" · ");
}

function renderComparison(body) {
  const restaurants = body.restaurants ?? [];
  renderDataVersion(body.dataVersion);
  renderRestaurantCards(restaurants);
  renderCoreMetrics(restaurants);
  renderTrends(restaurants, body.inspections ?? []);
  renderViolationPatterns(restaurants, body.violationPatterns ?? []);
  renderNeighborhoodContext(restaurants);
  elements.announcement.textContent = `Comparison loaded for ${restaurants.length} restaurants.`;
  elements.errorPanel.hidden = true;
  elements.results.hidden = false;
  elements.results.scrollIntoView({ behavior: "smooth", block: "start" });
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
  elements.pickerMessage.textContent = "Combining inspection and neighborhood metrics…";

  try {
    const url = new URL(functionUrl);
    url.searchParams.set("action", "compare");
    url.searchParams.set("camis", state.lastComparedIds.join(","));
    const body = await requestJson(url);
    renderComparison(body);
    elements.pickerMessage.textContent = "";
  } catch (error) {
    showError(error.message || "Comparison failed.");
    elements.pickerMessage.textContent = "";
  } finally {
    setBusy(elements.compareButton, false, "Compare selected restaurants");
  }
}

elements.search.addEventListener("input", () => {
  window.clearTimeout(state.searchTimer);
  state.searchTimer = window.setTimeout(runSearch, 280);
});

elements.search.addEventListener("keydown", (event) => {
  if (event.key === "Escape") closeSearchResults();
});

document.addEventListener("click", (event) => {
  if (!event.target.closest(".search-shell")) closeSearchResults();
});

elements.compareButton.addEventListener("click", compareSelected);
elements.retryButton.addEventListener("click", compareSelected);
elements.changeSelection.addEventListener("click", () => {
  elements.pickerPanel.scrollIntoView({ behavior: "smooth", block: "start" });
  elements.search.focus({ preventScroll: true });
});

renderSelectedRestaurants();
