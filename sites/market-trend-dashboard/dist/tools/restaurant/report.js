import { formatSnapshotDate } from "./lib/freshness.mjs";
import { auth, membersUnlocked } from "./lib/auth.mjs";
import {
  formatDate,
  formatDays,
  formatNumber,
  formatOutdoorStatus,
  formatPercent,
} from "./lib/metrics.mjs";
import { formatRiskBand, formatRiskObserved } from "./lib/risk.mjs";
import {
  buildCompetitorSummary,
  buildHealthSummary,
  buildNeighborhoodSummary,
  buildOpportunityLines,
  buildOutdoorLines,
  opportunityContext,
  outdoorContext,
  defaultReportSectionIds,
  normalizeReportText,
  reportFilename,
  reportSections,
  reportTypeConfig,
} from "./lib/report.mjs";
import { attachRestaurantSearch } from "./search.js";
import { SERIES_COLORS, TONE_COLORS, restaurantPoint } from "./lib/geo.mjs";
import { riskTone } from "./lib/risk.mjs";
import { buildLocatorSvg, loadNtaBoundaries } from "./map.js";
import { buildMetricSmallMultiples, buildScoreHistory } from "./charts.js";

// Bundled with the portal at tools/neighborhood/data/; absent when web/ is served alone.
const OPPORTUNITY_URL = "../neighborhood/data/neighborhood_opportunity.json";

// 1st, 2nd, 3rd, 4th ... 11th, 12th, 13th ... 21st.
function ordinal(n) {
  const tens = n % 100;
  const suffix = tens >= 11 && tens <= 13 ? "th" : ({ 1: "st", 2: "nd", 3: "rd" })[n % 10] ?? "th";
  return `${n}${suffix}`;
}

export function initReportGenerator({ functionUrl, requestJson, createElement }) {
  const extras = { outdoor: null, opportunity: null };

  async function loadOutdoorNtas() {
    if (!extras.outdoor) {
      const url = new URL(functionUrl);
      url.searchParams.set("action", "outdoor");
      extras.outdoor = requestJson(url, { timeoutMs: 20_000 }).then((body) => body.ntas ?? []);
      extras.outdoor.catch(() => {
        extras.outdoor = null;
      });
    }
    return extras.outdoor;
  }

  async function loadOpportunity() {
    if (!extras.opportunity) {
      extras.opportunity = fetch(new URL(OPPORTUNITY_URL, window.location.href), {
        headers: { Accept: "application/json" },
      }).then((response) => {
        if (!response.ok) throw new Error(`Opportunity data ${response.status}`);
        return response.json();
      });
      extras.opportunity.catch(() => {
        extras.opportunity = null;
      });
    }
    return extras.opportunity;
  }

  // Optional chapters never block the report: a failed source becomes an "unavailable" note.
  async function loadNeighborhoodExtras(body) {
    const [outdoor, opportunity] = await Promise.allSettled([loadOutdoorNtas(), loadOpportunity()]);
    return {
      ...body,
      outdoorNtas: outdoor.status === "fulfilled" ? outdoor.value : null,
      opportunityReport: opportunity.status === "fulfilled" ? opportunity.value : null,
    };
  }

  const elements = {
    typeOptions: [...document.querySelectorAll("[data-report-type]")],
    search: document.querySelector("#report-search"),
    searchResults: document.querySelector("#report-search-results"),
    searchSpinner: document.querySelector("#report-search-spinner"),
    selected: document.querySelector("#report-selected"),
    selectionCount: document.querySelector("#report-selection-count"),
    pickerMessage: document.querySelector("#report-picker-message"),
    generateButton: document.querySelector("#report-generate-button"),
    clientName: document.querySelector("#report-client-name"),
    clientCount: document.querySelector("#report-client-count"),
    analystNote: document.querySelector("#report-analyst-note"),
    noteCount: document.querySelector("#report-note-count"),
    sectionOptions: document.querySelector("#report-section-options"),
    restoreSections: document.querySelector("#report-restore-sections"),
    output: document.querySelector("#report-output"),
    document: document.querySelector("#report-document"),
    kindLabel: document.querySelector("#report-kind-label"),
    title: document.querySelector("#generated-report-title"),
    subtitle: document.querySelector("#report-subtitle"),
    clientLine: document.querySelector("#report-client-line"),
    meta: document.querySelector("#report-meta"),
    summarySection: document.querySelector("#report-summary-section"),
    summary: document.querySelector("#report-summary"),
    analystSection: document.querySelector("#report-analyst-section"),
    analystNoteOutput: document.querySelector("#report-analyst-note-output"),
    body: document.querySelector("#report-body"),
    limitations: document.querySelector("#report-limitations"),
    changeInputs: document.querySelector("#report-change-inputs"),
    printButton: document.querySelector("#report-print-button"),
    errorPanel: document.querySelector("#report-error-panel"),
    errorMessage: document.querySelector("#report-error-message"),
    retryButton: document.querySelector("#report-retry-button"),
    picker: document.querySelector("#report-tool .picker-panel"),
  };

  const state = {
    type: "health",
    selected: [],
    lastBody: null,
    previousTitle: null,
    enabledSections: Object.fromEntries(
      ["health", "competitor", "neighborhood"].map((type) => [
        type,
        new Set(defaultReportSectionIds(type)),
      ]),
    ),
  };

  function config() {
    return reportTypeConfig(state.type);
  }

  function enabledSections() {
    return state.enabledSections[state.type];
  }

  function hasValidSelection() {
    return state.selected.length >= config().min && state.selected.length <= config().max;
  }

  function hasEnabledSections() {
    return enabledSections().size > 0;
  }

  function invalidateReport() {
    state.lastBody = null;
    elements.output.hidden = true;
  }

  function updateGenerateState(busy = false) {
    elements.generateButton.disabled = busy || !hasValidSelection() || !hasEnabledSections();
  }

  function setBusy(busy) {
    updateGenerateState(busy);
    elements.generateButton.classList.toggle("is-loading", busy);
    elements.generateButton.firstChild.textContent = busy
      ? "Preparing report…"
      : "Generate customer report";
  }

  function renderSelected() {
    const currentConfig = config();
    elements.selected.replaceChildren();
    elements.selectionCount.textContent = `${state.selected.length} of ${currentConfig.max} selected`;
    updateGenerateState();

    if (state.selected.length === 0) {
      elements.selected.append(createElement("p", "selection-placeholder", currentConfig.placeholder));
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
      remove.addEventListener("click", () => {
        state.selected = state.selected.filter((candidate) => candidate.camis !== restaurant.camis);
        invalidateReport();
        renderSelected();
        elements.search.focus({ preventScroll: true });
      });
      chip.append(order, copy, remove);
      elements.selected.append(chip);
    });
  }

  function selectRestaurant(restaurant) {
    if (state.selected.some((candidate) => candidate.camis === restaurant.camis)) return;
    if (state.selected.length >= config().max) {
      elements.pickerMessage.textContent = `This report accepts up to ${config().max} restaurant${config().max === 1 ? "" : "s"}.`;
      return;
    }
    invalidateReport();
    state.selected.push(restaurant);
    elements.pickerMessage.textContent = "";
    renderSelected();
    if (state.selected.length < config().min) elements.search.focus();
    else elements.generateButton.focus();
  }

  function renderSectionOptions() {
    elements.sectionOptions.replaceChildren();
    reportSections(state.type).forEach((section) => {
      const label = createElement("label", "report-section-option");
      const checkbox = createElement("input");
      checkbox.type = "checkbox";
      checkbox.value = section.id;
      checkbox.checked = enabledSections().has(section.id);
      checkbox.addEventListener("change", () => {
        if (checkbox.checked) enabledSections().add(section.id);
        else enabledSections().delete(section.id);
        label.classList.toggle("is-selected", checkbox.checked);
        invalidateReport();
        updateGenerateState();
        elements.pickerMessage.textContent = hasEnabledSections()
          ? ""
          : "Select at least one report section before generating.";
      });
      label.classList.toggle("is-selected", checkbox.checked);
      label.append(checkbox, createElement("span", "", section.label));
      elements.sectionOptions.append(label);
    });
    updateGenerateState();
  }

  function updateCustomizationCount(input, output) {
    output.textContent = String(input.value.length);
  }

  function changeType(type) {
    state.type = type;
    const currentConfig = config();
    state.selected = state.selected.slice(0, currentConfig.max);
    invalidateReport();
    elements.errorPanel.hidden = true;
    elements.pickerMessage.textContent = "";
    elements.typeOptions.forEach((option) => {
      const active = option.dataset.reportType === type;
      option.classList.toggle("is-active", active);
      option.setAttribute("aria-checked", String(active));
    });
    elements.search.placeholder = currentConfig.max === 1
      ? "Select a restaurant to begin"
      : "Add two to four restaurants";
    renderSectionOptions();
    renderSelected();
  }

  function reportSection(title, intro = null) {
    const section = createElement("section", "report-section");
    section.append(createElement("h3", "", title));
    if (intro) section.append(createElement("p", "report-section-intro", intro));
    return section;
  }

  function metricGrid(metrics) {
    const grid = createElement("div", "report-metric-grid");
    metrics.forEach(({ label, value, note }) => {
      const card = createElement("div", "report-metric-card");
      card.append(createElement("span", "", label), createElement("strong", "", value));
      if (note) card.append(createElement("small", "", note));
      grid.append(card);
    });
    return grid;
  }

  function reportTable(headers, rows, firstColumnHeader = true) {
    const wrapper = createElement("div", "report-table-wrap");
    const table = createElement("table", "report-table");
    const head = createElement("thead");
    const headRow = createElement("tr");
    headers.forEach((header) => {
      const cell = createElement("th", "", header);
      cell.scope = "col";
      headRow.append(cell);
    });
    head.append(headRow);
    const body = createElement("tbody");
    rows.forEach((row) => {
      const tr = createElement("tr");
      row.forEach((value, index) => {
        const cell = createElement(firstColumnHeader && index === 0 ? "th" : "td", "", value);
        if (firstColumnHeader && index === 0) cell.scope = "row";
        tr.append(cell);
      });
      body.append(tr);
    });
    table.append(head, body);
    wrapper.append(table);
    return wrapper;
  }

  function definitionGrid(rows) {
    const grid = createElement("dl", "report-definition-grid");
    rows.forEach(([label, value]) => {
      const row = createElement("div");
      row.append(createElement("dt", "", label), createElement("dd", "", value));
      grid.append(row);
    });
    return grid;
  }

  function renderHeader(type, restaurants, body) {
    const currentConfig = reportTypeConfig(type);
    const primary = restaurants[0];
    elements.kindLabel.textContent = currentConfig.label;
    if (type === "competitor") {
      elements.title.textContent = "Selected Restaurant Competitor Set";
      elements.subtitle.textContent = restaurants.map((restaurant) => restaurant.dba || restaurant.camis).join(" · ");
    } else if (type === "neighborhood") {
      elements.title.textContent = primary.nta_name || "Neighborhood Market Profile";
      elements.subtitle.textContent = `Anchored by ${primary.dba || primary.camis} · ${primary.cuisine_description || "Cuisine unavailable"}`;
    } else {
      elements.title.textContent = primary.dba || primary.camis;
      elements.subtitle.textContent = [primary.address, primary.boro, primary.zipcode, primary.cuisine_description]
        .filter(Boolean)
        .join(" · ");
    }
    elements.meta.replaceChildren();
    [
      `Data as of ${formatDate(body.dataVersion?.data_as_of_date)}`,
      body.dataVersion?.snapshot_id
        ? `Inspection update ${formatSnapshotDate(body.dataVersion.snapshot_id)} (${body.dataVersion.snapshot_id})`
        : "Inspection update unavailable",
      body.dataVersion?.enrichment_id
        ? `Neighborhood data ${formatSnapshotDate(body.dataVersion.enrichment_id)} (${body.dataVersion.enrichment_id})`
        : null,
      `Prepared ${new Intl.DateTimeFormat("en-US", { month: "short", day: "numeric", year: "numeric" }).format(new Date())}`,
    ].filter(Boolean).forEach((value) => elements.meta.append(createElement("span", "", value)));
    const clientName = normalizeReportText(elements.clientName.value, 80);
    elements.clientLine.textContent = clientName ? `Prepared for ${clientName}` : "";
    elements.clientLine.hidden = !clientName;
    elements.limitations.textContent = currentConfig.limitation;
  }

  function renderSummary(items) {
    elements.summary.replaceChildren();
    items.forEach((item) => elements.summary.append(createElement("li", "", item)));
  }

  function renderCustomization() {
    elements.summarySection.hidden = !enabledSections().has("summary");
    const analystNote = normalizeReportText(elements.analystNote.value, 600, { multiline: true });
    elements.analystNoteOutput.textContent = analystNote;
    elements.analystSection.hidden = !analystNote;
  }

  function appendEnabled(parent, sectionId, section) {
    if (enabledSections().has(sectionId)) parent.append(section);
  }

  // Print-safe locator: SVG drawn from the bundled NTA outlines, no map tiles.
  function locationSection(title, intro, { restaurants, focusCodes, colors, zoomToFocus = true }) {
    const section = reportSection(title, intro);
    const figure = createElement("figure", "report-map");
    const placeholder = createElement("p", "report-map-status", "Drawing map…");
    figure.append(placeholder);
    const caption = createElement("figcaption", "report-map-caption");
    section.append(figure, caption);
    const points = restaurants.map((restaurant, index) => ({
      point: restaurantPoint(restaurant),
      label: restaurants.length > 1 ? String(index + 1) : "●",
      color: colors[index],
    }));
    loadNtaBoundaries()
      .then((boundaries) => {
        figure.replaceChildren(buildLocatorSvg({
          boundaries,
          focusCodes,
          points,
          zoomToFocus,
          label: `${title}: ${restaurants.map((restaurant) => restaurant.dba || restaurant.camis).join(", ")}`,
        }));
      })
      .catch(() => {
        placeholder.textContent = "The neighborhood boundaries could not be loaded, so the map is omitted.";
      });
    const missing = restaurants.filter((restaurant, index) => !points[index].point);
    caption.textContent = [
      restaurants.length > 1
        ? `${restaurants.map((restaurant, index) => `${index + 1} ${restaurant.dba || restaurant.camis}${restaurant.nta_name ? ` (${restaurant.nta_name})` : ""}`).join(" · ")}.`
        : null,
      "Shaded: matched 2020 NTA. Outlines: NYC DCP 2020 Neighborhood Tabulation Areas.",
      missing.length ? `No geocoded point: ${missing.map((restaurant) => restaurant.dba || restaurant.camis).join(", ")}.` : null,
    ].filter(Boolean).join(" ");
    return section;
  }

  function renderPatterns(patterns) {
    const list = createElement("ol", "report-pattern-list");
    if (patterns.length === 0) {
      list.append(createElement("li", "", "No repeated violation codes were found in the current history."));
      return list;
    }
    patterns.forEach((pattern) => {
      const item = createElement("li");
      item.append(
        createElement("strong", "", `${pattern.violation_code} · ${formatNumber(pattern.inspection_occurrences, { integer: true })} inspections`),
        createElement("p", "", pattern.violation_description || "Description unavailable"),
        createElement("small", "", `Last seen ${formatDate(pattern.last_seen_date)}`),
      );
      list.append(item);
    });
    return list;
  }

  function renderHealth(body) {
    const restaurant = body.restaurant;
    const risk = body.riskProfile;
    renderHeader("health", [restaurant], body);
    renderSummary(buildHealthSummary(restaurant, risk));
    renderCustomization();
    elements.body.replaceChildren();

    const snapshot = reportSection("Current snapshot");
    snapshot.append(metricGrid([
      { label: "Latest grade", value: restaurant.latest_grade || "—", note: formatDate(restaurant.latest_inspection_date) },
      { label: "Latest scored inspection", value: formatNumber(restaurant.latest_scored_score ?? restaurant.latest_score, { integer: true }), note: "Lower is better" },
      { label: "Recent routine average", value: formatNumber(restaurant.recent_routine_mean_score), note: "Up to three routine inspections" },
      { label: "Risk profile", value: risk.risk_score === null ? "—" : `${risk.risk_score} / 100`, note: formatRiskBand(risk.risk_band) },
      { label: "Critical event rate", value: formatPercent(restaurant.critical_inspection_rate), note: `${restaurant.critical_inspection_count ?? "—"} of ${restaurant.inspection_count ?? "—"} events` },
      { label: "Since inspection", value: formatDays(restaurant.days_since_last_inspection), note: "From source data date" },
      { label: "Repeated codes", value: formatNumber(restaurant.repeated_violation_code_count, { integer: true }), note: "Seen in at least two events" },
    ]));

    const drivers = reportSection("Explainable risk drivers", "Unavailable components are excluded from the score denominator.");
    drivers.append(reportTable(
      ["Component", "Observed evidence", "Points"],
      (body.components ?? []).map((component) => [
        component.label,
        formatRiskObserved(component.id, risk),
        component.available ? `${component.points} / ${component.maxPoints}` : `— / ${component.maxPoints}`,
      ]),
    ));

    const location = locationSection("Location", [restaurant.address, restaurant.boro, restaurant.zipcode].filter(Boolean).join(", ") || null, {
      restaurants: [restaurant],
      focusCodes: [restaurant.nta_code],
      colors: [TONE_COLORS[riskTone(risk.risk_band)] ?? TONE_COLORS.neutral],
    });

    const history = reportSection("Recent inspection history", "Up to five most recent scored or recorded inspection events. Shaded bands mark grade ranges A (0–13), B (14–27) and C (28+).");
    history.append(buildScoreHistory(body.inspections ?? [], { label: "Inspection score history" }));
    history.append(reportTable(
      ["Date", "Inspection type", "Score", "Grade", "Critical violations"],
      (body.inspections ?? []).map((inspection) => [
        formatDate(inspection.inspection_date),
        inspection.inspection_type || "—",
        formatNumber(inspection.score, { integer: true }),
        inspection.grade || "—",
        formatNumber(inspection.critical_violation_count, { integer: true }),
      ]),
    ));

    const patterns = reportSection("Repeated violation evidence");
    patterns.append(renderPatterns(body.violationPatterns ?? []));

    const context = reportSection("Neighborhood context", "NTA 2020 geography with the current 2024 ACS enrichment.");
    context.append(definitionGrid([
      ["Neighborhood", restaurant.nta_name || "Not matched"],
      ["Population", formatNumber(restaurant.population, { integer: true })],
      ["Restaurants per 1,000", formatNumber(restaurant.restaurants_per_1000_population)],
      ["Cuisine concentration (HHI)", formatNumber(restaurant.cuisine_hhi)],
      ["NTA critical-inspection rate", formatPercent(restaurant.nta_critical_inspection_rate)],
      ["Outdoor dining penetration", formatPercent(restaurant.outdoor_dining_penetration)],
    ]));
    appendEnabled(elements.body, "snapshot", snapshot);
    appendEnabled(elements.body, "location", location);
    appendEnabled(elements.body, "drivers", drivers);
    appendEnabled(elements.body, "history", history);
    appendEnabled(elements.body, "patterns", patterns);
    appendEnabled(elements.body, "context", context);
  }

  function renderCompetitor(body) {
    const restaurants = body.restaurants ?? [];
    renderHeader("competitor", restaurants, body);
    renderSummary(buildCompetitorSummary(restaurants));
    renderCustomization();
    elements.body.replaceChildren();

    const location = locationSection("Location map", "Numbered points follow the column order of the tables below.", {
      restaurants,
      focusCodes: restaurants.map((restaurant) => restaurant.nta_code),
      colors: SERIES_COLORS,
    });

    const overview = reportSection("Inspection comparison", "Rates use inspection events as the denominator.");
    const names = restaurants.map((restaurant) => restaurant.dba || restaurant.camis);
    const scoreMax = Math.max(35, ...restaurants.map((restaurant) => Number(restaurant.latest_scored_score ?? restaurant.latest_score) || 0), ...restaurants.map((restaurant) => Number(restaurant.recent_routine_mean_score) || 0));
    overview.append(buildMetricSmallMultiples({
      names,
      metrics: [
        { label: "Latest scored inspection", note: "Lower is better", values: restaurants.map((restaurant) => restaurant.latest_scored_score ?? restaurant.latest_score), format: (value) => formatNumber(value, { integer: true }), max: scoreMax, lowerIsBetter: true },
        { label: "Recent routine average", note: "Lower is better", values: restaurants.map((restaurant) => restaurant.recent_routine_mean_score), format: (value) => formatNumber(value), max: scoreMax, lowerIsBetter: true },
        { label: "Critical-inspection rate", note: "Lower is better", values: restaurants.map((restaurant) => restaurant.critical_inspection_rate), format: (value) => formatPercent(value), max: 1, lowerIsBetter: true },
        { label: "Grade A share", note: "Higher is better", values: restaurants.map((restaurant) => restaurant.grade_a_share), format: (value) => formatPercent(value), max: 1 },
      ],
    }));
    const headers = ["Metric", ...names];
    overview.append(reportTable(headers, [
      ["Latest grade", ...restaurants.map((restaurant) => restaurant.latest_grade || "—")],
      ["Latest scored inspection", ...restaurants.map((restaurant) => formatNumber(restaurant.latest_scored_score ?? restaurant.latest_score, { integer: true }))],
      ["Recent routine average", ...restaurants.map((restaurant) => formatNumber(restaurant.recent_routine_mean_score))],
      ["Days since inspection", ...restaurants.map((restaurant) => formatDays(restaurant.days_since_last_inspection))],
      ["Critical-inspection rate", ...restaurants.map((restaurant) => formatPercent(restaurant.critical_inspection_rate))],
      ["Repeated violation codes", ...restaurants.map((restaurant) => formatNumber(restaurant.repeated_violation_code_count, { integer: true }))],
      ["Grade A share", ...restaurants.map((restaurant) => formatPercent(restaurant.grade_a_share))],
      ["Outdoor dining", ...restaurants.map((restaurant) => formatOutdoorStatus(restaurant.outdoor_dining_status))],
    ]));

    const neighborhood = reportSection("Neighborhood market comparison", "Context is descriptive and does not establish a causal advantage.");
    neighborhood.append(reportTable(headers, [
      ["NTA", ...restaurants.map((restaurant) => restaurant.nta_name || "Not matched")],
      ["Population", ...restaurants.map((restaurant) => formatNumber(restaurant.population, { integer: true }))],
      ["Restaurants per 1,000", ...restaurants.map((restaurant) => formatNumber(restaurant.restaurants_per_1000_population))],
      ["Cuisine HHI", ...restaurants.map((restaurant) => formatNumber(restaurant.cuisine_hhi))],
      ["NTA critical rate", ...restaurants.map((restaurant) => formatPercent(restaurant.nta_critical_inspection_rate))],
      ["Poverty rate", ...restaurants.map((restaurant) => formatPercent(restaurant.poverty_rate))],
      ["Transit commute share", ...restaurants.map((restaurant) => formatPercent(restaurant.public_transit_share))],
    ]));

    const evidence = reportSection("Repeated violation evidence");
    const grouped = new Map();
    (body.violationPatterns ?? []).forEach((pattern) => {
      const current = grouped.get(String(pattern.camis)) ?? [];
      current.push(pattern);
      grouped.set(String(pattern.camis), current);
    });
    const cards = createElement("div", "report-competitor-patterns");
    restaurants.forEach((restaurant) => {
      const card = createElement("div", "report-pattern-card");
      card.append(createElement("h4", "", restaurant.dba || restaurant.camis));
      card.append(renderPatterns((grouped.get(String(restaurant.camis)) ?? []).slice(0, 3)));
      cards.append(card);
    });
    evidence.append(cards);
    appendEnabled(elements.body, "location", location);
    appendEnabled(elements.body, "inspection", overview);
    appendEnabled(elements.body, "neighborhood", neighborhood);
    appendEnabled(elements.body, "patterns", evidence);
  }

  function renderNeighborhood(body) {
    const restaurant = body.restaurant;
    renderHeader("neighborhood", [restaurant], body);
    renderSummary(buildNeighborhoodSummary(restaurant));
    renderCustomization();
    elements.body.replaceChildren();

    const market = reportSection("Market snapshot");
    market.append(metricGrid([
      { label: "Population", value: formatNumber(restaurant.population, { integer: true }), note: restaurant.nta_name || "Matched NTA" },
      { label: "Restaurant density", value: formatNumber(restaurant.restaurants_per_1000_population), note: "Per 1,000 residents" },
      { label: "Active restaurants", value: formatNumber(restaurant.nta_restaurant_count, { integer: true }), note: "Current source snapshot" },
      { label: "Cuisine HHI", value: formatNumber(restaurant.cuisine_hhi), note: "Concentration indicator" },
      { label: "NTA critical rate", value: formatPercent(restaurant.nta_critical_inspection_rate), note: "Inspection-event denominator" },
      { label: "Outdoor penetration", value: formatPercent(restaurant.outdoor_dining_penetration), note: "Accepted matches only" },
    ]));

    const location = locationSection("Neighborhood map", `${restaurant.nta_name || "The matched NTA"} is shaded within ${restaurant.boro || "its borough"}; the point is the anchor restaurant.`, {
      restaurants: [restaurant],
      focusCodes: [restaurant.nta_code],
      colors: [SERIES_COLORS[0]],
      zoomToFocus: false,
    });

    const demographics = reportSection("Population and commute context", "Additive ACS measures aggregated to the matched NTA.");
    demographics.append(definitionGrid([
      ["Poverty rate", formatPercent(restaurant.poverty_rate)],
      ["Renter share", formatPercent(restaurant.renter_share)],
      ["Unemployment rate", formatPercent(restaurant.unemployment_rate)],
      ["Public transit commute", formatPercent(restaurant.public_transit_share)],
      ["Walk commute", formatPercent(restaurant.walk_share)],
      ["Bachelor's degree or higher", formatPercent(restaurant.bachelors_or_higher_share)],
    ]));

    const anchor = reportSection("Anchor restaurant context", "The selected restaurant anchors geography; it does not represent the entire market.");
    anchor.append(definitionGrid([
      ["Restaurant", restaurant.dba || restaurant.camis],
      ["Cuisine", restaurant.cuisine_description || "—"],
      ["Latest grade / scored inspection", `${restaurant.latest_scored_grade || restaurant.latest_grade || "—"} / ${formatNumber(restaurant.latest_scored_score ?? restaurant.latest_score, { integer: true })}`],
      ["Same-cuisine peer group", formatNumber(restaurant.peer_group_size, { integer: true })],
      ["Critical-inspection rate", formatPercent(restaurant.critical_inspection_rate)],
      ["Outdoor dining", formatOutdoorStatus(restaurant.outdoor_dining_status)],
    ]));

    const outdoorSection = reportSection(
      "Outdoor dining market",
      "Dining Out NYC licenses in the matched neighborhood, compared with the city. Market context only: sidewalk or roadway eligibility is not assessed.",
    );
    const outdoor = outdoorContext(body.outdoorNtas, restaurant.nta_code);
    if (outdoor) {
      outdoorSection.append(metricGrid([
        { label: "Outdoor share", value: formatPercent(outdoor.penetration), note: `${formatNumber(outdoor.outdoor_count, { integer: true })} of ${formatNumber(outdoor.restaurant_count, { integer: true })} restaurants` },
        { label: "City rate", value: formatPercent(outdoor.city_penetration), note: `Borough ${formatPercent(outdoor.borough_penetration)}` },
        { label: "Unlicensed candidates", value: formatNumber(outdoor.candidate_count, { integer: true }), note: "Restaurants without a license" },
      ]));
      const notes = createElement("ul", "report-notes");
      buildOutdoorLines(outdoor, restaurant).forEach((line) => notes.append(createElement("li", "", line)));
      outdoorSection.append(notes);
    } else {
      outdoorSection.append(createElement("p", "report-section-intro", body.outdoorNtas === null
        ? "Outdoor dining data could not be loaded for this report."
        : "This neighborhood has no outdoor dining record in the current data."));
    }

    const opportunitySection = reportSection(
      "Location opportunity and cuisine supply",
      "From the Neighborhood Opportunity tool, at its default weights. Supply-side evidence only.",
    );
    const opportunity = opportunityContext(body.opportunityReport, restaurant.nta_code, restaurant.cuisine_description);
    if (opportunity?.status === "ranked") {
      opportunitySection.append(metricGrid([
        { label: "Location score", value: `${formatNumber(opportunity.score)} / 100`, note: `Rank ${formatNumber(opportunity.rank, { integer: true })} of ${formatNumber(opportunity.total, { integer: true })}` },
        ...opportunity.factors.filter((factor) => factor.weight > 0).map((factor) => ({
          label: factor.label,
          value: ordinal(Math.round(factor.percentile * 100)),
          note: `percentile · weight ${factor.weight}`,
        })),
      ]));
    }
    const opportunityLines = buildOpportunityLines(opportunity);
    if (opportunityLines.length) {
      const notes = createElement("ul", "report-notes");
      opportunityLines.forEach((line) => notes.append(createElement("li", "", line)));
      opportunitySection.append(notes);
    } else {
      opportunitySection.append(createElement("p", "report-section-intro", body.opportunityReport === null
        ? "Neighborhood Opportunity data could not be loaded for this report."
        : "This neighborhood is not in the Neighborhood Opportunity ranking."));
    }

    const interpretation = reportSection("Interpretation boundaries");
    const list = createElement("ul", "report-notes");
    [
      "Restaurant density and cuisine HHI describe supply composition; neither proves unmet demand.",
      "The DOHMH source covers active establishments and cannot measure openings or closures reliably.",
      "Median household income is omitted because tract medians cannot be summed or averaged into a valid NTA median.",
      "Dining Out no-match means no accepted entity match, not that a restaurant is ineligible.",
    ].forEach((note) => list.append(createElement("li", "", note)));
    interpretation.append(list);
    appendEnabled(elements.body, "market", market);
    appendEnabled(elements.body, "location", location);
    appendEnabled(elements.body, "demographics", demographics);
    appendEnabled(elements.body, "anchor", anchor);
    appendEnabled(elements.body, "outdoor", outdoorSection);
    appendEnabled(elements.body, "opportunity", opportunitySection);
    appendEnabled(elements.body, "boundaries", interpretation);
  }

  function renderReport(body) {
    state.lastBody = body;
    if (state.type === "competitor") renderCompetitor(body);
    else if (state.type === "neighborhood") renderNeighborhood(body);
    else renderHealth(body);
    elements.errorPanel.hidden = true;
    elements.output.hidden = false;
    elements.output.scrollIntoView({ behavior: "smooth", block: "start" });
  }

  function showError(message) {
    elements.errorMessage.textContent = message || "Unexpected error.";
    elements.errorPanel.hidden = false;
    elements.output.hidden = true;
    elements.errorPanel.scrollIntoView({ behavior: "smooth", block: "center" });
  }

  async function generateReport() {
    if (!hasValidSelection()) return;
    if (!hasEnabledSections()) {
      elements.pickerMessage.textContent = "Select at least one report section before generating.";
      return;
    }
    if (!functionUrl) {
      showError("The frontend is missing its Supabase project URL.");
      return;
    }
    setBusy(true);
    elements.pickerMessage.textContent = "Assembling validated evidence into a client-ready layout…";
    try {
      const url = new URL(functionUrl);
      url.searchParams.set("action", state.type === "competitor" ? "compare" : "profile");
      url.searchParams.set("camis", state.selected.map((restaurant) => restaurant.camis).join(","));
      let body = await requestJson(url, { timeoutMs: 20_000 });
      if (state.type === "neighborhood") body = await loadNeighborhoodExtras(body);
      renderReport(body);
      elements.pickerMessage.textContent = "";
    } catch (error) {
      showError(error.message || "Report generation failed.");
      elements.pickerMessage.textContent = "";
    } finally {
      setBusy(false);
    }
  }

  function restoreDocumentTitle() {
    if (state.previousTitle) {
      document.title = state.previousTitle;
      state.previousTitle = null;
    }
    document.body.classList.remove("printing-report");
  }

  elements.typeOptions.forEach((option) => {
    option.addEventListener("click", () => changeType(option.dataset.reportType));
  });
  elements.clientName.addEventListener("input", () => {
    updateCustomizationCount(elements.clientName, elements.clientCount);
    invalidateReport();
  });
  elements.analystNote.addEventListener("input", () => {
    updateCustomizationCount(elements.analystNote, elements.noteCount);
    invalidateReport();
  });
  elements.restoreSections.addEventListener("click", () => {
    state.enabledSections[state.type] = new Set(defaultReportSectionIds(state.type));
    elements.pickerMessage.textContent = "";
    invalidateReport();
    renderSectionOptions();
  });
  const search = attachRestaurantSearch({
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
  elements.generateButton.addEventListener("click", generateReport);
  elements.retryButton.addEventListener("click", generateReport);
  elements.changeInputs.addEventListener("click", () => {
    elements.picker.scrollIntoView({ behavior: "smooth", block: "start" });
    elements.search.focus({ preventScroll: true });
  });
  elements.printButton.addEventListener("click", () => {
    if (!state.lastBody) return;
    // Print / Save as PDF is members-only; the button is hidden while signed out, and this
    // catches a sign-out in another tab.
    if (!membersUnlocked(auth)) {
      window.location.assign(auth.signInUrl());
      return;
    }
    state.previousTitle = document.title;
    const restaurants = state.type === "competitor"
      ? state.lastBody.restaurants ?? []
      : [state.lastBody.restaurant];
    document.title = reportFilename(state.type, restaurants, state.lastBody.dataVersion);
    document.body.classList.add("printing-report");
    window.print();
  });
  window.addEventListener("afterprint", restoreDocumentTitle);

  renderSectionOptions();
  updateCustomizationCount(elements.clientName, elements.clientCount);
  updateCustomizationCount(elements.analystNote, elements.noteCount);
  renderSelected();
  return { focus: () => search.focus() };
}
