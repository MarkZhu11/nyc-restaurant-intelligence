import { formatEvidenceConfidence, formatRiskBand, riskTone } from "./lib/risk.mjs";
import {
  complaintCountLabel,
  describeTriageLift,
  isNtaCode,
  neighborhoodOptionLabel,
  sortNeighborhoodsByName,
  summarizeComplaints,
} from "./lib/triage.mjs";

// Neighborhood triage list (action=neighborhoods / action=triage) and the 311 complaint
// section of a single risk profile. onAnalyze(restaurant) opens a restaurant's profile.
export function initNeighborhoodTriage({
  functionUrl,
  requestJson,
  createElement,
  renderDataVersion,
  onAnalyze,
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
  };
  const state = { loaded: false, loading: null, controller: null };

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
          createElement("small", "triage-evidence", `${formatEvidenceConfidence(restaurant.evidence_confidence)} evidence`),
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
        row.append(
          createElement("td", "triage-rank", restaurant.nta_rank),
          name,
          createElement("td", "triage-score", restaurant.risk_score),
          band,
          complaints,
          action,
        );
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
      renderRows(body.restaurants ?? []);
      elements.panel.hidden = false;
      setMessage("");
      elements.panel.scrollIntoView({ behavior: "smooth", block: "start" });
    } catch (error) {
      if (error.name !== "AbortError") setMessage(error.message || "Neighborhood ranking failed.");
    } finally {
      elements.button.disabled = !isNtaCode(elements.select.value);
    }
  }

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
  if (new URLSearchParams(window.location.search).get("tool") === "risk") loadNeighborhoods();
  elements.button.addEventListener("click", showTriage);

  return { loadNeighborhoods, renderComplaints };
}
