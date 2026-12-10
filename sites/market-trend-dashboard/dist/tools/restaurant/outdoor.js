import { freshnessSummary } from "./lib/freshness.mjs";
import { csvFilename, downloadCsv } from "./lib/csv.mjs";
import { formatDate, formatNumber, formatPercent } from "./lib/metrics.mjs";
import {
  adoptionTone,
  barPercent,
  candidateFlags,
  formatAdoptionBand,
  formatScore,
  scoreComponentInfo,
  scoreComponents,
  boroughOptions,
  candidateEvidence,
  candidatesCsv,
  cityPenetration,
  filterNtas,
  complianceChecklist,
  formatTier,
  sortNtas,
  tierCounts,
  tierTone,
} from "./lib/outdoor.mjs";
import { RAMPS, TONE_COLORS, buildChoroplethScale } from "./lib/geo.mjs";
import { buildLegend, createMap } from "./map.js";

const ADOPTION_PIN_COLORS = {
  very_high: "#4253c9",
  high: "#5d6fd6",
  moderate: TONE_COLORS.warning,
  low: "#8a94a6",
};

function formatPoints(value) {
  if (!Number.isFinite(value)) return "—";
  const points = value * 100;
  return `${points >= 0 ? "+" : "−"}${Math.abs(points).toFixed(1)} pts`;
}

export function initOutdoorAnalyzer({ functionUrl, requestJson, createElement, locations }) {
  const elements = {
    borough: document.querySelector("#outdoor-borough"),
    tier: document.querySelector("#outdoor-tier"),
    query: document.querySelector("#outdoor-query"),
    ntaCount: document.querySelector("#outdoor-nta-count"),
    citySummary: document.querySelector("#outdoor-city-summary"),
    ntaList: document.querySelector("#outdoor-nta-list"),
    empty: document.querySelector("#outdoor-empty"),
    results: document.querySelector("#outdoor-results"),
    title: document.querySelector("#outdoor-results-title"),
    dataVersion: document.querySelector("#outdoor-data-version"),
    announcement: document.querySelector("#outdoor-announcement"),
    stats: document.querySelector("#outdoor-nta-stats"),
    verdict: document.querySelector("#outdoor-verdict"),
    candidatesNote: document.querySelector("#outdoor-candidates-note"),
    candidatesBody: document.querySelector("#outdoor-candidates tbody"),
    compliance: document.querySelector("#outdoor-compliance"),
    scoring: document.querySelector("#outdoor-scoring"),
    exportButton: document.querySelector("#outdoor-export"),
    errorPanel: document.querySelector("#outdoor-error-panel"),
    errorMessage: document.querySelector("#outdoor-error-message"),
    retryButton: document.querySelector("#outdoor-retry-button"),
    map: document.querySelector("#outdoor-map"),
    mapNote: document.querySelector("#outdoor-map-note"),
    mapLegend: document.querySelector("#outdoor-map-legend"),
  };
  let map = null;

  const state = {
    loaded: false,
    loading: null,
    ntas: [],
    complianceChecks: [],
    selected: null,
    candidates: [],
    controller: null,
    retry: null,
  };

  function showError(message, retry) {
    state.retry = retry;
    elements.errorMessage.textContent = message;
    elements.errorPanel.hidden = false;
  }

  function renderDataVersion(version) {
    if (!version) {
      elements.dataVersion.textContent = "";
      return;
    }
    const fresh = freshnessSummary(version);
    elements.dataVersion.textContent = [
      `Data as of ${fresh.dataAsOfText}`,
      `inspection update ${fresh.update}`,
      fresh.neighborhoodUpdate ? `neighborhood data ${fresh.neighborhoodUpdate}` : null,
    ]
      .filter(Boolean)
      .join(" · ");
    elements.dataVersion.title = `Snapshot ${version.snapshot_id ?? "—"} · enrichment ${version.enrichment_id ?? "—"}`;
  }

  function renderNtaList() {
    const filtered = sortNtas(
      filterNtas(state.ntas, {
        borough: elements.borough.value,
        tier: elements.tier.value,
        query: elements.query.value,
      }),
    );
    const maxPenetration = Math.max(...state.ntas.map((nta) => Number(nta.penetration ?? 0)), 0.01);
    elements.ntaCount.textContent = `${filtered.length} of ${state.ntas.length}`;
    elements.ntaList.replaceChildren();

    if (filtered.length === 0) {
      elements.ntaList.append(createElement("p", "selection-placeholder", "No neighborhood matches these filters."));
      return;
    }

    for (const nta of filtered) {
      const button = createElement("button", "outdoor-nta-row");
      button.type = "button";
      button.setAttribute("role", "listitem");
      button.dataset.nta = nta.nta_code;
      button.classList.toggle("is-active", state.selected?.nta_code === nta.nta_code);

      const copy = createElement("span", "outdoor-nta-copy");
      copy.append(
        createElement("strong", "", nta.nta_name ?? nta.nta_code),
        createElement(
          "small",
          "",
          `${nta.nta_code} · ${nta.borough ?? "—"} · ${formatNumber(nta.outdoor_count, { integer: true })} of ${formatNumber(nta.restaurant_count, { integer: true })}`,
        ),
      );
      const bar = createElement("span", "outdoor-bar");
      const fill = createElement("span", `outdoor-bar-fill ${tierTone(nta.penetration_tier)}`);
      fill.style.width = `${barPercent(nta.penetration, maxPenetration)}%`;
      bar.append(fill);
      const value = createElement("span", "outdoor-nta-value", formatPercent(nta.penetration));

      button.append(copy, value, bar);
      button.addEventListener("click", () => selectNta(nta.nta_code));
      elements.ntaList.append(button);
    }
  }

  function renderCitySummary() {
    const city = cityPenetration(state.ntas);
    const counts = tierCounts(state.ntas);
    // The tier threshold is the view's city_penetration; the summed counts match it.
    const rate = state.ntas[0]?.city_penetration ?? city.penetration;
    elements.citySummary.textContent =
      `City rate ${formatPercent(rate)} (${formatNumber(city.outdoor, { integer: true })} of ` +
      `${formatNumber(city.restaurants, { integer: true })} restaurants). ` +
      `${counts.high} neighborhoods above it, ${counts.low} below, ${counts.typical} near it.`;
  }

  function renderBoroughs() {
    const current = elements.borough.value;
    elements.borough.replaceChildren(new Option("All boroughs", "all"));
    for (const borough of boroughOptions(state.ntas)) {
      elements.borough.append(new Option(borough, borough));
    }
    elements.borough.value = current && [...elements.borough.options].some((o) => o.value === current) ? current : "all";
  }

  function renderStats(nta) {
    elements.stats.replaceChildren();
    const rows = [
      ["Outdoor penetration", `${formatPercent(nta.penetration)} (95%: ${formatPercent(nta.penetration_lower_95)}–${formatPercent(nta.penetration_upper_95)})`],
      ["Tier", formatTier(nta.penetration_tier)],
      ["City rate", formatPercent(nta.city_penetration)],
      [`${nta.borough ?? "Borough"} rate`, formatPercent(nta.borough_penetration)],
      ["Restaurants", formatNumber(nta.restaurant_count, { integer: true })],
      ["With outdoor license", formatNumber(nta.outdoor_count, { integer: true })],
      ["Sidewalk / roadway", `${formatNumber(nta.sidewalk_outdoor_count, { integer: true })} / ${formatNumber(nta.roadway_outdoor_count, { integer: true })}`],
      ["Without any match", formatNumber(nta.candidate_count, { integer: true })],
      ["Possible license match (not counted)", formatNumber(nta.pending_review_count, { integer: true })],
      ["Outdoor vs. borough", formatPoints(Number(nta.penetration) - Number(nta.borough_penetration))],
    ];
    for (const [label, value] of rows) {
      const wrapper = createElement("div");
      wrapper.append(createElement("dt", "", label), createElement("dd", "", value));
      elements.stats.append(wrapper);
    }

    const index = Number(nta.penetration_index);
    if (nta.penetration_tier === "high") {
      elements.verdict.textContent =
        `Outdoor dining is clearly more common here than citywide (${Number.isFinite(index) ? `${index.toFixed(1)}×` : "above"} the city rate). ` +
        `${formatNumber(nta.candidate_count, { integer: true })} restaurants have no Dining Out license; they are listed below.`;
    } else if (nta.penetration_tier === "insufficient_sample") {
      elements.verdict.textContent = "Fewer than 30 restaurants, so the rate is too noisy to compare with the city.";
    } else {
      elements.verdict.textContent =
        `This neighborhood is ${formatTier(nta.penetration_tier).toLowerCase()}. The list below is shown for reference; ` +
        "peer evidence is weaker outside above-rate neighborhoods.";
    }
  }

  function scoreCell(candidate) {
    const cell = createElement("td", "outdoor-score-cell");
    const head = createElement("div", "outdoor-score-head");
    head.append(
      createElement("strong", "outdoor-score-value", formatScore(candidate.adoption_score)),
      createElement("span", `metric-badge ${adoptionTone(candidate.adoption_band)}`, formatAdoptionBand(candidate.adoption_band)),
    );
    const bar = createElement("div", "outdoor-score-bar");
    const components = scoreComponents(candidate);
    const gate = candidate.shared_address_venue ? 0.5 : 1;
    components.forEach((component, index) => {
      const segment = createElement("span", `outdoor-score-segment outdoor-series-${index + 1}`);
      segment.style.width = `${Math.max(0, Number(component.points ?? 0) * gate)}%`;
      segment.title = `${component.label}: ${Number(component.points ?? 0).toFixed(1)} of ${component.maxPoints}`;
      bar.append(segment);
    });
    bar.setAttribute(
      "aria-label",
      components.map((component) => `${component.label} ${Number(component.points ?? 0).toFixed(0)} of ${component.maxPoints}`).join(", "),
    );
    cell.append(head, bar);
    return cell;
  }

  function renderCandidates(body) {
    const { candidates, nta, candidateLimit } = body;
    state.candidates = candidates;
    elements.candidatesBody.replaceChildren();
    const shown = candidates.length;
    const total = Number(nta.candidate_count ?? shown);
    elements.candidatesNote.textContent =
      `Showing ${formatNumber(shown, { integer: true })} of ${formatNumber(total, { integer: true })}` +
      `${shown < total && shown >= candidateLimit ? ` (highest ${candidateLimit} scores)` : ""}, ordered by adoption score. ` +
      "Hover the bar for each component's points.";

    if (shown === 0) {
      const row = createElement("tr");
      const cell = createElement("td", "", "Every restaurant here already has a Dining Out license or a possible license match.");
      cell.colSpan = 5;
      row.append(cell);
      elements.candidatesBody.append(row);
      return;
    }

    for (const candidate of candidates) {
      const row = createElement("tr");
      const name = createElement("th", "metric-name");
      name.scope = "row";
      name.append(
        createElement("strong", "", candidate.dba ?? candidate.camis),
        createElement("small", "", `${candidate.address ?? "—"} · CAMIS ${candidate.camis}`),
      );
      const why = createElement("td", "outdoor-why");
      why.append(createElement("span", "", candidateEvidence(candidate).join("; ")));
      for (const flag of candidateFlags(candidate)) {
        why.append(createElement("span", `outdoor-flag outdoor-flag-${flag.id}`, flag.label));
      }
      const compliance = createElement("td", "outdoor-checklist-cell");
      const list = createElement("ul", "outdoor-checklist");
      for (const item of complianceChecklist(candidate)) {
        const line = createElement("li", `check-${item.status}`);
        line.title = item.note;
        line.append(
          createElement("span", "check-mark", { ok: "✓", warn: "!", check: "?" }[item.status]),
          createElement("span", "", item.label),
        );
        list.append(line);
      }
      compliance.append(list);
      name.classList.add("card-title");
      const score = scoreCell(candidate);
      score.dataset.label = "Adoption score";
      const cuisine = createElement("td", "", candidate.cuisine_description ?? "—");
      cuisine.dataset.label = "Cuisine";
      why.dataset.label = "Evidence and flags";
      compliance.dataset.label = "Before you apply";
      row.append(score, name, cuisine, why, compliance);
      elements.candidatesBody.append(row);
    }
    renderScoring(candidates[0]);
  }

  function renderScoring(sample) {
    elements.scoring.replaceChildren();
    const components = sample ? scoreComponents(sample) : [];
    const items = components.length
      ? components
      : Object.entries(scoreComponentInfo).map(([id, info]) => ({ id, ...info, maxPoints: null }));
    items.forEach((component, index) => {
      const item = createElement("li");
      const title = createElement("div", "outdoor-scoring-title");
      title.append(
        createElement("span", `outdoor-score-swatch outdoor-series-${index + 1}`),
        createElement("strong", "", component.label),
        createElement("span", "outdoor-scoring-points", component.maxPoints === null ? "" : `${component.maxPoints} pts`),
      );
      item.append(title, createElement("p", "", component.description));
      elements.scoring.append(item);
    });
    const gate = createElement("li", "outdoor-scoring-gate");
    gate.append(
      createElement("strong", "", "Shared address gate"),
      createElement("p", "", "Five or more restaurants at one address (food hall, mall, airport): the score is halved. These adopted at under 1%."),
    );
    elements.scoring.append(gate);
  }

  function renderMap() {
    if (!elements.map) return;
    map ??= createMap(elements.map, { ariaLabel: "Outdoor dining penetration map" });
    const byCode = new Map(state.ntas.map((nta) => [nta.nta_code, nta]));
    const tiered = state.ntas.filter((nta) => nta.penetration_tier !== "insufficient_sample");
    const scale = buildChoroplethScale(tiered.map((nta) => nta.penetration), {
      ramp: RAMPS.green,
      format: (value) => formatPercent(value, 0),
    });
    map.setChoropleth({
      valueFor(code) {
        const nta = byCode.get(code);
        return nta && nta.penetration_tier !== "insufficient_sample" ? nta.penetration : null;
      },
      colorFor: scale.colorFor,
      tooltip(code) {
        const nta = byCode.get(code);
        if (!nta) return "No restaurants in the snapshot";
        return `${formatPercent(nta.penetration)} outdoor (${formatNumber(nta.outdoor_count, { integer: true })} of ${formatNumber(nta.restaurant_count, { integer: true })}) · ${formatTier(nta.penetration_tier)}`;
      },
      onSelect(code) {
        if (byCode.has(code)) selectNta(code);
      },
    });
    elements.mapLegend.replaceChildren(buildLegend({
      title: "Share of restaurants with a Dining Out license",
      items: [...scale.legend, { color: "#eef1f7", label: "Under 30 restaurants or none" }],
      note: "Quantile classes. Darker means outdoor dining is more common.",
    }));
    fitBorough();
  }

  function fitBorough() {
    if (!map) return;
    const borough = elements.borough.value;
    if (state.selected?.nta_code) return;
    if (borough === "all") map.showCity();
    else map.ready.then(() => map.fitNtas(map.ntaCodes(borough), { maxZoom: 13 })).catch(() => {});
  }

  async function renderCandidatePins(nta, candidates, signal) {
    if (!map) return;
    map.highlightNtas([nta.nta_code], { fit: true });
    map.setPins([], { fit: false });
    if (candidates.length === 0 || !locations) return;
    elements.mapNote.textContent = "Locating candidates…";
    const points = await locations.lookup(candidates.map((candidate) => candidate.camis), { signal });
    const pins = candidates.map((candidate) => ({
      id: candidate.camis,
      point: points.get(String(candidate.camis)) ?? null,
      color: ADOPTION_PIN_COLORS[candidate.adoption_band] ?? TONE_COLORS.neutral,
      radius: candidate.adoption_band === "very_high" ? 7 : 5.5,
      title: `${candidate.dba ?? candidate.camis} · score ${formatScore(candidate.adoption_score)}`,
      lines: [
        candidate.address,
        candidate.cuisine_description,
        `Adoption score ${formatScore(candidate.adoption_score)} · ${formatAdoptionBand(candidate.adoption_band)}`,
        candidateEvidence(candidate).join("; "),
      ],
    }));
    const located = pins.filter((pin) => pin.point).length;
    map.setPins(pins, { includeNtas: [nta.nta_code], maxZoom: 16 });
    elements.mapNote.textContent = located
      ? `${nta.nta_name}: ${located} of ${candidates.length} candidates mapped, coloured by adoption band. Click another neighborhood to switch.`
      : locations.listPinsAvailable === false
        ? `${nta.nta_name} is outlined. Candidate pins need the updated data service (the locations action) to be deployed.`
        : `${nta.nta_name} is outlined; none of the listed candidates has a geocoded point.`;
    const legendItems = [
      { color: ADOPTION_PIN_COLORS.very_high, label: "Very high" },
      { color: ADOPTION_PIN_COLORS.high, label: "High" },
      { color: ADOPTION_PIN_COLORS.moderate, label: "Moderate" },
      { color: ADOPTION_PIN_COLORS.low, label: "Low" },
    ];
    const pinLegend = buildLegend({ title: "Candidate pins: adoption band", items: legendItems, shape: "dot" });
    pinLegend.dataset.role = "pins";
    elements.mapLegend.querySelector('[data-role="pins"]')?.remove();
    elements.mapLegend.prepend(pinLegend);
  }

  function renderCompliance() {
    elements.compliance.replaceChildren();
    for (const check of state.complianceChecks) {
      const item = createElement("li");
      const status = check.data_status === "manual_only" ? "Check on site" : "Not in public data yet";
      item.append(
        createElement("strong", "", check.label),
        createElement("span", "metric-badge warning", status),
        createElement("p", "", check.rule_summary),
        createElement("small", "", `Data needed: ${check.candidate_data_source}`),
      );
      elements.compliance.append(item);
    }
  }

  async function loadOverview() {
    if (state.loaded) return;
    if (state.loading) return state.loading;
    if (!functionUrl) {
      showError("The data service is not configured.", loadOverview);
      return;
    }
    elements.errorPanel.hidden = true;
    elements.citySummary.textContent = "Loading neighborhoods…";
    const url = new URL(functionUrl);
    url.searchParams.set("action", "outdoor");
    state.loading = requestJson(url)
      .then((body) => {
        state.ntas = body.ntas ?? [];
        state.complianceChecks = body.complianceChecks ?? [];
        state.loaded = true;
        renderDataVersion(body.dataVersion);
        state.dataVersion = body.dataVersion ?? null;
      state.dataVersion = body.dataVersion ?? state.dataVersion;
        renderBoroughs();
        renderCitySummary();
        renderNtaList();
        renderCompliance();
        renderMap();
      })
      .catch((error) => {
        elements.citySummary.textContent = "";
        showError(error.message || "Neighborhoods could not be loaded.", loadOverview);
      })
      .finally(() => {
        state.loading = null;
      });
    return state.loading;
  }

  async function selectNta(code) {
    state.controller?.abort();
    state.controller = new AbortController();
    elements.errorPanel.hidden = true;
    state.selected = state.ntas.find((nta) => nta.nta_code === code) ?? { nta_code: code };
    renderNtaList();
    elements.announcement.textContent = `Loading ${state.selected.nta_name ?? code}.`;

    const url = new URL(functionUrl);
    url.searchParams.set("action", "outdoor_candidates");
    url.searchParams.set("nta", code);
    try {
      const body = await requestJson(url, { signal: state.controller.signal });
      state.selected = body.nta;
      elements.title.textContent = `${body.nta.nta_name ?? code} · ${body.nta.nta_code}`;
      renderDataVersion(body.dataVersion);
      state.dataVersion = body.dataVersion ?? state.dataVersion;
      renderStats(body.nta);
      renderCandidates(body);
      elements.empty.hidden = true;
      elements.results.hidden = false;
      elements.announcement.textContent = `${body.candidates.length} candidates loaded.`;
      const locationUrl = new URL(window.location.href);
      locationUrl.searchParams.set("nta", code);
      window.history.replaceState({}, "", locationUrl);
      await renderCandidatePins(body.nta, body.candidates ?? [], state.controller.signal);
    } catch (error) {
      if (error.name === "AbortError") return;
      showError(error.message || "Candidates could not be loaded.", () => selectNta(code));
    }
  }

  function exportCsv() {
    if (!state.selected || state.candidates.length === 0) return;
    downloadCsv(
      csvFilename("outdoor-candidates", state.selected.nta_code, state.dataVersion?.snapshot_id),
      candidatesCsv(state.candidates, state.selected, state.dataVersion),
    );
  }

  for (const control of [elements.borough, elements.tier]) {
    control.addEventListener("change", renderNtaList);
  }
  elements.borough.addEventListener("change", () => {
    const borough = elements.borough.value;
    if (!map) return;
    if (borough === "all") map.showCity();
    else map.ready.then(() => map.fitNtas(map.ntaCodes(borough), { maxZoom: 13 })).catch(() => {});
  });
  elements.query.addEventListener("input", renderNtaList);
  elements.exportButton.addEventListener("click", exportCsv);
  elements.retryButton.addEventListener("click", () => state.retry?.());

  return {
    async activate() {
      await loadOverview();
      const requested = new URLSearchParams(window.location.search).get("nta");
      if (requested && !state.selected && state.ntas.some((nta) => nta.nta_code === requested)) {
        await selectNta(requested);
      }
    },
    focus() {
      elements.tier.focus({ preventScroll: true });
    },
  };
}
