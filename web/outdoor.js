import { formatDate, formatNumber, formatPercent, gradeTone } from "./lib/metrics.mjs";
import {
  barPercent,
  boroughOptions,
  candidateEvidence,
  candidatesCsv,
  cityPenetration,
  filterNtas,
  formatCompliance,
  formatTier,
  sortNtas,
  tierCounts,
  tierTone,
} from "./lib/outdoor.mjs";

export function initOutdoorAnalyzer({ functionUrl, requestJson, createElement }) {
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
    exportButton: document.querySelector("#outdoor-export"),
    errorPanel: document.querySelector("#outdoor-error-panel"),
    errorMessage: document.querySelector("#outdoor-error-message"),
    retryButton: document.querySelector("#outdoor-retry-button"),
  };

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
    elements.dataVersion.textContent = [
      `Snapshot ${version.snapshot_id ?? "—"}`,
      `enrichment ${version.enrichment_id ?? "—"}`,
      `data as of ${formatDate(version.data_as_of_date)}`,
    ].join(" · ");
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
      ["Match pending review", formatNumber(nta.pending_review_count, { integer: true })],
      ["Outdoor vs. borough", formatPercent(Number(nta.penetration) - Number(nta.borough_penetration))],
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

  function renderCandidates(body) {
    const { candidates, nta, candidateLimit } = body;
    state.candidates = candidates;
    elements.candidatesBody.replaceChildren();
    const shown = candidates.length;
    const total = Number(nta.candidate_count ?? shown);
    elements.candidatesNote.textContent =
      `Showing ${formatNumber(shown, { integer: true })} of ${formatNumber(total, { integer: true })}` +
      `${shown < total && shown >= candidateLimit ? ` (first ${candidateLimit})` : ""}. Ordered by outdoor restaurants within 100 m, ` +
      "then by how common outdoor seating is for the same cuisine here. This is an ordering, not a score.";

    if (shown === 0) {
      const row = createElement("tr");
      const cell = createElement("td", "", "Every restaurant here already has a Dining Out license or a match under review.");
      cell.colSpan = 6;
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
      const grade = createElement("td");
      grade.append(createElement("span", `metric-badge ${gradeTone(candidate.latest_grade)}`, candidate.latest_grade || "—"));
      const nearby = createElement("td", "", formatNumber(candidate.nearby_outdoor_count_100m, { integer: true }));
      const why = createElement("td", "outdoor-why", candidateEvidence(candidate).join("; "));
      const compliance = createElement("td");
      compliance.append(createElement("span", "metric-badge", formatCompliance(candidate.compliance_status)));
      row.append(name, createElement("td", "", candidate.cuisine_description ?? "—"), grade, nearby, why, compliance);
      elements.candidatesBody.append(row);
    }
  }

  function renderCompliance() {
    elements.compliance.replaceChildren();
    for (const check of state.complianceChecks) {
      const item = createElement("li");
      const status = check.data_status === "manual_only" ? "Manual check" : "Data not loaded";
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
        renderBoroughs();
        renderCitySummary();
        renderNtaList();
        renderCompliance();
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
      renderStats(body.nta);
      renderCandidates(body);
      elements.empty.hidden = true;
      elements.results.hidden = false;
      elements.announcement.textContent = `${body.candidates.length} candidates loaded.`;
      const locationUrl = new URL(window.location.href);
      locationUrl.searchParams.set("nta", code);
      window.history.replaceState({}, "", locationUrl);
    } catch (error) {
      if (error.name === "AbortError") return;
      showError(error.message || "Candidates could not be loaded.", () => selectNta(code));
    }
  }

  function exportCsv() {
    if (!state.selected || state.candidates.length === 0) return;
    const blob = new Blob([candidatesCsv(state.candidates, state.selected)], { type: "text/csv" });
    const link = document.createElement("a");
    link.href = URL.createObjectURL(blob);
    link.download = `outdoor-candidates-${state.selected.nta_code}.csv`;
    link.click();
    URL.revokeObjectURL(link.href);
  }

  for (const control of [elements.borough, elements.tier]) {
    control.addEventListener("change", renderNtaList);
  }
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
