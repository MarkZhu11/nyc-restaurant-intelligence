import { formatRiskBand, riskTone } from "./lib/risk.mjs";
import {
  complaintCountLabel,
  describeTriageLift,
  isNtaCode,
  neighborhoodOptionLabel,
  sortNeighborhoodsByName,
  summarizeComplaints,
  triageCsv,
  triageTopDriver,
} from "./lib/triage.mjs";
import { csvFilename, downloadCsv } from "./lib/csv.mjs";
import { RAMPS, TONE_COLORS, buildChoroplethScale } from "./lib/geo.mjs";
import { buildLegend, createMap } from "./map.js";
import { buildStackedBar } from "./charts.js";

function percentLabel(value, digits = 1) {
  const numeric = Number(value);
  return Number.isFinite(numeric) ? `${(numeric * 100).toFixed(digits)}%` : "—";
}

// Neighborhood triage list (action=neighborhoods / action=triage) and the 311 complaint
// section of a single risk profile. onAnalyze(restaurant) opens a restaurant's profile.
export function initNeighborhoodTriage({
  functionUrl,
  requestJson,
  createElement,
  renderDataVersion,
  onAnalyze,
  locations,
}) {
  const elements = {
    select: document.querySelector("#triage-nta"),
    button: document.querySelector("#triage-button"),
    message: document.querySelector("#triage-message"),
    panel: document.querySelector("#risk-triage"),
    version: document.querySelector("#triage-data-version"),
    summary: document.querySelector("#triage-summary"),
    stats: document.querySelector("#triage-stats"),
    rows: document.querySelector("#triage-rows"),
    complaintHeadline: document.querySelector("#risk-311-headline"),
    complaintRows: document.querySelector("#risk-311"),
    complaintRecent: document.querySelector("#risk-311-recent"),
    overviewMap: document.querySelector("#risk-overview-map"),
    overviewLegend: document.querySelector("#risk-overview-legend"),
    triageMap: document.querySelector("#triage-map"),
    triageMapNote: document.querySelector("#triage-map-note"),
    triageLegend: document.querySelector("#triage-map-legend"),
    bands: document.querySelector("#triage-bands"),
    download: document.querySelector("#triage-download"),
  };
  const state = { loaded: false, loading: null, controller: null, neighborhoods: [], overview: null, triage: null, lastList: null };

  function choroplethOptions() {
    const ranked = state.neighborhoods.filter((row) => row.nta_risk_rank !== null && row.nta_risk_rank !== undefined);
    const byCode = new Map(state.neighborhoods.map((row) => [row.nta_code, row]));
    const scale = buildChoroplethScale(ranked.map((row) => row.expected_c_range_rate), {
      ramp: RAMPS.rust,
      format: (value) => percentLabel(value, 0),
    });
    return {
      scale,
      ranked: ranked.length,
      options: {
        valueFor(code) {
          const row = byCode.get(code);
          return row && row.nta_risk_rank !== null && row.nta_risk_rank !== undefined ? row.expected_c_range_rate : null;
        },
        colorFor: scale.colorFor,
        tooltip(code) {
          const row = byCode.get(code);
          if (!row) return "No rated restaurants";
          if (row.nta_risk_rank === null || row.nta_risk_rank === undefined) {
            return `Unranked: ${row.rated_restaurants} rated restaurants (needs 20)`;
          }
          return `Expected C-range ${percentLabel(row.expected_c_range_rate)} · rank #${row.nta_risk_rank} of ${ranked.length} · ${row.high + row.elevated} high or elevated`;
        },
        onSelect(code) {
          if (!byCode.has(code)) return;
          elements.select.value = code;
          elements.button.disabled = false;
          showTriage();
        },
      },
    };
  }

  function legendFor(scale) {
    return buildLegend({
      title: "Expected share of next routine inspections in the C range",
      items: [...scale.legend, { color: "#eeeee8", label: "Unranked or no data" }],
      note: "Quantile classes across ranked neighborhoods. Click a neighborhood to rank its restaurants.",
    });
  }

  function renderOverviewMap() {
    if (!elements.overviewMap || state.neighborhoods.length === 0) return;
    const { scale, options } = choroplethOptions();
    state.overview ??= createMap(elements.overviewMap, { ariaLabel: "Neighborhood inspection risk map" });
    state.overview.setChoropleth(options);
    state.overview.showCity();
    elements.overviewLegend.replaceChildren(legendFor(scale));
  }

  async function renderTriageMap(neighborhood, restaurants, signal) {
    if (!elements.triageMap) return;
    state.triage ??= createMap(elements.triageMap, { ariaLabel: `Ranked restaurants in ${neighborhood.nta_name}` });
    // Plain outlines here so the band-coloured pins stay readable; the
    // citywide choropleth lives on the overview map.
    elements.triageLegend.replaceChildren(
      buildLegend({
        title: "Pins: risk band · number = rank in this neighborhood",
        shape: "pin",
        items: [
          { color: TONE_COLORS.negative, label: "High" },
          { color: TONE_COLORS.warning, label: "Elevated" },
          { color: TONE_COLORS.watch, label: "Watch" },
          { color: TONE_COLORS.positive, label: "Low" },
        ],
      }),
    );
    state.triage.highlightNtas([neighborhood.nta_code], { fit: true });
    state.triage.setPins([], { fit: false });
    elements.triageMapNote.textContent = "Locating ranked restaurants…";
    const points = locations ? await locations.lookup(restaurants.map((row) => row.camis), { signal }) : new Map();
    const pins = restaurants.map((restaurant) => ({
      id: restaurant.camis,
      point: points.get(String(restaurant.camis)) ?? null,
      color: TONE_COLORS[riskTone(restaurant.risk_band)] ?? TONE_COLORS.neutral,
      label: restaurant.nta_rank,
      z: 1000 - Number(restaurant.nta_rank || 0),
      title: `#${restaurant.nta_rank} ${restaurant.dba || restaurant.camis}`,
      lines: [
        restaurant.address,
        restaurant.cuisine_description,
        `Score ${restaurant.risk_score} · ${formatRiskBand(restaurant.risk_band)} band`,
        complaintCountLabel(restaurant),
      ],
      action: { label: "Open risk profile", onClick: () => onAnalyze(restaurant) },
    }));
    const located = pins.filter((pin) => pin.point).length;
    if (!located) elements.triageLegend.replaceChildren();
    state.triage.setPins(pins, { includeNtas: [neighborhood.nta_code], maxZoom: 16 });
    elements.triageMapNote.textContent = located
      ? `${located} of ${restaurants.length} ranked restaurants mapped. Pins are numbered by rank; click one to open its profile.`
      : locations?.listPinsAvailable === false
        ? "The neighborhood is outlined. Restaurant pins need the updated data service (the locations action) to be deployed."
        : "None of these restaurants has a geocoded location in the source record.";
  }

  function renderBands(neighborhood) {
    if (!elements.bands) return;
    elements.bands.replaceChildren(buildStackedBar({
      label: "Rated restaurants by risk band",
      segments: [
        { label: "High", value: neighborhood.high, className: "tone-negative" },
        { label: "Elevated", value: neighborhood.elevated, className: "tone-warning" },
        { label: "Watch", value: neighborhood.watch, className: "tone-watch" },
        { label: "Low", value: neighborhood.low, className: "tone-positive" },
      ],
    }));
  }

  function setMessage(text) {
    elements.message.textContent = text;
  }

  async function loadNeighborhoods() {
    if (state.loaded || state.loading || !functionUrl) return state.loading;
    const url = new URL(functionUrl);
    url.searchParams.set("action", "neighborhoods");
    state.loading = requestJson(url)
      .then((body) => {
        const neighborhoods = sortNeighborhoodsByName(body.neighborhoods ?? []);
        const placeholder = createElement("option", "", "Choose a neighborhood");
        placeholder.value = "";
        elements.select.replaceChildren(
          placeholder,
          ...neighborhoods.map((neighborhood) => {
            const option = createElement("option", "", neighborhoodOptionLabel(neighborhood));
            option.value = neighborhood.nta_code;
            return option;
          }),
        );
        elements.select.disabled = neighborhoods.length === 0;
        state.loaded = true;
        state.neighborhoods = body.neighborhoods ?? [];
        renderOverviewMap();
        setMessage(neighborhoods.length ? "" : "No ranked neighborhoods are published yet.");
      })
      .catch((error) => {
        elements.select.replaceChildren(createElement("option", "", "Neighborhoods unavailable"));
        setMessage(error.message || "Neighborhood list failed to load.");
      })
      .finally(() => {
        state.loading = null;
      });
    return state.loading;
  }

  function renderStats(neighborhood) {
    const rows = [
      ["Rated restaurants", `${neighborhood.rated_restaurants} of ${neighborhood.restaurants}`],
      ["High · Elevated", `${neighborhood.high} · ${neighborhood.elevated}`],
      [
        "Neighborhood rank",
        neighborhood.nta_risk_rank === null || neighborhood.nta_risk_rank === undefined
          ? "Unranked (fewer than 20 rated restaurants)"
          : `#${neighborhood.nta_risk_rank} by expected C-range share`,
      ],
      [
        "Expected C-range share",
        `${(Number(neighborhood.expected_c_range_rate) * 100).toFixed(1)}% of next routine inspections`,
      ],
      [
        "311 food complaints, 12 months",
        `${neighborhood.complaints_311_365d ?? 0} at ${neighborhood.restaurants_with_311_365d ?? 0} restaurants`,
      ],
      ["311 per 100 restaurants", String(neighborhood.complaints_311_per_100_restaurants ?? "—")],
    ];
    elements.stats.replaceChildren(
      ...rows.map(([label, value]) => {
        const row = createElement("div");
        row.append(createElement("dt", "", label), createElement("dd", "", value));
        return row;
      }),
    );
  }

  function renderRows(restaurants) {
    elements.rows.replaceChildren(
      ...restaurants.map((restaurant) => {
        const row = createElement("tr");
        const name = createElement("td", "triage-name");
        name.append(
          createElement("strong", "", restaurant.dba || "Unnamed restaurant"),
          createElement(
            "small",
            "",
            [restaurant.cuisine_description, restaurant.address].filter(Boolean).join(" · "),
          ),
        );
        const band = createElement("td");
        band.append(
          createElement("span", `risk-band ${riskTone(restaurant.risk_band)}`, formatRiskBand(restaurant.risk_band)),
        );
        const complaints = createElement(
          "td",
          Number(restaurant.complaints_365d) > 0 ? "triage-311 has-complaints" : "triage-311",
          complaintCountLabel(restaurant),
        );
        const action = createElement("td");
        const open = createElement("button", "secondary-button triage-open", "Profile");
        open.type = "button";
        open.setAttribute("aria-label", `Open risk profile for ${restaurant.dba || restaurant.camis}`);
        open.addEventListener("click", () => onAnalyze(restaurant));
        action.append(open);
        const score = createElement("td", "triage-score", restaurant.risk_score);
        const driver = triageTopDriver(restaurant);
        if (driver) {
          const why = createElement("span", "why-inline");
          why.append(
            createElement("span", "", "Mostly"),
            document.createTextNode(" "),
            createElement("span", "", driver.label),
            document.createTextNode(" "),
            createElement("span", "", `${driver.points} of ${driver.maxPoints} points`),
          );
          score.append(why);
        }
        const rank = createElement("td", "triage-rank card-corner", restaurant.nta_rank);
        name.classList.add("card-title");
        score.dataset.label = "Score";
        band.dataset.label = "Band";
        complaints.dataset.label = "311 · last 12 months";
        action.classList.add("card-action");
        row.append(rank, name, score, band, complaints, action);
        return row;
      }),
    );
  }

  async function showTriage() {
    const nta = elements.select.value;
    if (!isNtaCode(nta) || !functionUrl) return;
    state.controller?.abort();
    state.controller = new AbortController();
    elements.button.disabled = true;
    setMessage("Ranking rated restaurants in this neighborhood…");
    try {
      const url = new URL(functionUrl);
      url.searchParams.set("action", "triage");
      url.searchParams.set("nta", nta);
      url.searchParams.set("limit", "25");
      const body = await requestJson(url, { signal: state.controller.signal });
      const neighborhood = body.neighborhood;
      renderDataVersion(body.dataVersion, elements.version);
      elements.summary.textContent = `${neighborhood.nta_name} (${neighborhood.nta_code}). ${describeTriageLift(neighborhood)}`;
      renderStats(neighborhood);
      renderBands(neighborhood);
      renderRows(body.restaurants ?? []);
      state.lastList = { neighborhood, restaurants: body.restaurants ?? [], dataVersion: body.dataVersion ?? null };
      elements.panel.hidden = false;
      setMessage("");
      elements.panel.scrollIntoView({ behavior: "smooth", block: "start" });
      await renderTriageMap(neighborhood, body.restaurants ?? [], state.controller.signal);
    } catch (error) {
      if (error.name !== "AbortError") setMessage(error.message || "Neighborhood ranking failed.");
    } finally {
      elements.button.disabled = !isNtaCode(elements.select.value);
    }
  }

  function exportTriage() {
    if (!state.lastList || state.lastList.restaurants.length === 0) return;
    const { neighborhood, restaurants, dataVersion } = state.lastList;
    const csv = triageCsv(restaurants, neighborhood, dataVersion);
    downloadCsv(csvFilename("risk-triage", neighborhood.nta_code, dataVersion?.snapshot_id), csv);
  }

  elements.download?.addEventListener("click", exportTriage);

  function renderComplaints(complaints311) {
    const summary = summarizeComplaints(complaints311);
    elements.complaintHeadline.textContent = summary.headline;
    elements.complaintHeadline.dataset.state = summary.state;
    elements.complaintRows.replaceChildren(
      ...summary.rows.map(([label, value]) => {
        const row = createElement("div");
        row.append(createElement("dt", "", label), createElement("dd", "", value));
        return row;
      }),
    );
    elements.complaintRecent.replaceChildren(
      ...summary.recent.map((item) => {
        const entry = createElement("li");
        entry.append(
          createElement("strong", "", item.date),
          createElement("span", "", [item.type, item.descriptor].filter(Boolean).join(" · ")),
          createElement("small", "", item.status || ""),
        );
        return entry;
      }),
    );
  }

  elements.select.addEventListener("change", () => {
    elements.button.disabled = !isNtaCode(elements.select.value);
  });
  // Load lazily: when the risk tab is opened, or immediately on a ?tool=risk deep link.
  document.querySelector('[data-tool="risk"]')?.addEventListener("click", loadNeighborhoods);
  // ?tool=risk&nta=MN0302 opens that neighborhood's triage list directly (examples, shared links).
  const linkParams = new URLSearchParams(window.location.search);
  if (linkParams.get("tool") === "risk") {
    loadNeighborhoods()?.then(() => {
      const nta = linkParams.get("nta");
      if (!isNtaCode(nta) || linkParams.get("camis")) return;
      if (!state.neighborhoods?.some((row) => row.nta_code === nta)) return;
      elements.select.value = nta;
      elements.button.disabled = false;
      showTriage();
    });
  }
  elements.button.addEventListener("click", showTriage);

  return { loadNeighborhoods, renderComplaints };
}
