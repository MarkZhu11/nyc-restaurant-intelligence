const CONFIG = window.MARKET_TREND_CONFIG || {};

const STATE = {
  view: "discover",
  discoveryCards: [],
  discoverySource: "loading",
  catalog: [],
  latest: [],
  monitoringSource: "loading",
  selected: null,
  refreshedAt: null,
};

const PAGE_COPY = {
  discover: {
    kicker: "This week's review queue",
    heading: "Candidates ranked for investigation",
    description:
      "Discovery Score ranks what deserves review; it does not certify a market trend.",
  },
  watchlist: {
    kicker: "Insufficient evidence is a result",
    heading: "Signals accumulating comparable history",
    description:
      "These candidates remain below validation gates and cannot support market-opportunity claims.",
  },
  validated: {
    kicker: "Evidence gates passed",
    heading: "Validated attention trends",
    description:
      "Validation requires at least 12 comparable weeks, independent sources, persistence, and a stable sampling frame.",
  },
};

const label = (value) => String(value ?? "unknown").replaceAll("_", " ");
const MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
// "2026-11-22" or an ISO timestamp -> "Nov 22, 2026"; parsed by hand so time zones cannot shift it.
const readableDate = (value) => {
  const match = /^(\d{4})-(\d{2})-(\d{2})/.exec(String(value ?? ""));
  if (!match) return value ?? null;
  return `${MONTHS[Number(match[2]) - 1]} ${Number(match[3])}, ${match[1]}`;
};
const shortDate = (value) => String(readableDate(value) ?? "").replace(/, \d{4}$/, "");
const percent = (value) => `${Math.round(Number(value ?? 0) * 100)}%`;
const confidenceLabel = (value) => {
  if (value == null) return "Unknown";
  if (value >= 0.8) return "High";
  if (value >= 0.5) return "Medium";
  if (value >= 0.25) return "Low";
  return "Very low";
};

function element(tag, className, text) {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (text != null) node.textContent = text;
  return node;
}

function safeLink(url) {
  try {
    const parsed = new URL(url);
    return ["http:", "https:"].includes(parsed.protocol) ? parsed.href : null;
  } catch {
    return null;
  }
}

async function view(name, query = "") {
  if (!CONFIG.supabaseUrl || !CONFIG.publishableKey) throw new Error("missing config");
  const response = await fetch(
    `${CONFIG.supabaseUrl}/rest/v1/${name}${query ? `?${query}` : ""}`,
    { headers: { Accept: "application/json", apikey: CONFIG.publishableKey } },
  );
  if (!response.ok) throw new Error(`${name} ${response.status}`);
  return response.json();
}

async function fetchJson(path) {
  const response = await fetch(path);
  if (!response.ok) throw new Error(`${path} ${response.status}`);
  return response.json();
}

function offlineCatalog(report) {
  return (report.trend_definitions || []).map((definition) => {
    const card = (report.cards || []).find((row) => row.trend_id === definition.trend_id);
    return {
      ...definition,
      card_id: card?.card_id ?? null,
      week_end: card?.week_end ?? null,
      decision_readiness: card?.decision_readiness ?? null,
      tracking_status: card ? "published" : "awaiting_first_run",
    };
  });
}

async function loadDiscovery() {
  try {
    const rows = await view(
      "trend_discovery_latest_api",
      "select=*&order=discovery_score.desc,canonical_label.asc",
    );
    if (!rows.length) throw new Error("empty discovery view");
    STATE.discoveryCards = rows.map((row) => ({ ...row, ...(row.card_json || {}) }));
    STATE.discoverySource = "live discovery API";
  } catch {
    const report = await fetchJson("./data/trend_discovery.json");
    STATE.discoveryCards = report.candidate_cards || [];
    STATE.discoverySource = "validated discovery snapshot";
  }
}

async function loadMonitoring() {
  try {
    const [catalogRows, latestRows] = await Promise.all([
      view("market_trend_catalog_api", "select=*"),
      view("market_trend_latest_api", "select=*&order=week_end.desc,trend_id.asc"),
    ]);
    STATE.catalog = catalogRows;
    STATE.latest = latestRows;
    STATE.monitoringSource = "live monitoring API";
  } catch {
    const report = await fetchJson("./data/weekly_market_trends.json");
    STATE.catalog = offlineCatalog(report);
    STATE.latest = (report.cards || []).map((card) => ({
      ...card,
      label: card.entity.name,
      geography_id: card.geography.code,
      card_json: card,
    }));
    STATE.monitoringSource = "validated monitoring snapshot";
  }
  STATE.catalog = rankCatalog(STATE.catalog);
  if (!STATE.selected || !STATE.catalog.some((row) => row.trend_id === STATE.selected)) {
    STATE.selected = STATE.catalog[0]?.trend_id ?? null;
  }
}

function rankCatalog(catalogRows) {
  const latestByTopic = new Map();
  for (const row of STATE.latest) {
    const current = latestByTopic.get(row.trend_id);
    if (!current || String(row.week_end) > String(current.week_end)) {
      latestByTopic.set(row.trend_id, row);
    }
  }
  return [...catalogRows]
    .map((row) => ({ ...row, latestRow: latestByTopic.get(row.trend_id) }))
    .sort((left, right) => {
      const published = Number(Boolean(right.latestRow)) - Number(Boolean(left.latestRow));
      if (published) return published;
      const date = String(right.week_end ?? "").localeCompare(String(left.week_end ?? ""));
      if (date) return date;
      const rightConfidence = Number(
        right.latestRow?.card_json?.confidence?.metric_confidence ?? 0,
      );
      const leftConfidence = Number(
        left.latestRow?.card_json?.confidence?.metric_confidence ?? 0,
      );
      return rightConfidence - leftConfidence || left.label.localeCompare(right.label);
    });
}

async function load() {
  await Promise.all([loadDiscovery(), loadMonitoring()]);
  STATE.refreshedAt = new Date();
}

function cardsForView() {
  const cards = [...STATE.discoveryCards].sort(
    (left, right) =>
      Number(right.discovery_score ?? 0) - Number(left.discovery_score ?? 0) ||
      left.canonical_label.localeCompare(right.canonical_label),
  );
  if (STATE.view === "discover") {
    return cards.filter((card) => Number(card.unique_documents ?? 0) > 0);
  }
  if (STATE.view === "watchlist") {
    return cards.filter((card) =>
      [
        "new_candidate",
        "watching",
        "emerging_candidate",
        "insufficient_history",
        "sampling_frame_changed",
      ].includes(card.lifecycle_status),
    );
  }
  return cards.filter((card) => card.lifecycle_status === "validated_attention_trend");
}

function metricCell(name, value, detail) {
  const cell = element("div", "candidate-metric");
  cell.append(
    element("span", null, name),
    element("strong", null, value),
    element("small", null, detail),
  );
  return cell;
}

function candidateEvidence(card) {
  const section = element("div", "candidate-evidence");
  section.append(element("h4", null, "Traceable evidence"));
  const list = element("div", "candidate-evidence-list");
  for (const evidence of (card.evidence || []).slice(0, 4)) {
    const row = element("div", "candidate-evidence-row");
    const copy = element("div");
    copy.append(
      element("strong", null, evidence.title),
      element(
        "small",
        null,
        [
          evidence.publisher || evidence.source,
          readableDate(evidence.published_at),
          label(evidence.evidence_window),
        ]
          .filter(Boolean)
          .join(" · "),
      ),
    );
    const href = safeLink(evidence.url);
    if (href) {
      const link = element("a", null, "Source ↗");
      link.href = href;
      link.target = "_blank";
      link.rel = "noopener noreferrer";
      row.append(copy, link);
    } else {
      row.append(copy);
    }
    list.append(row);
  }
  if (!list.childElementCount) {
    list.append(element("p", "candidate-muted", "No document evidence in this completed week."));
  }
  section.append(list);
  return section;
}

function candidateCard(card, index) {
  const article = element("article", "candidate-card");
  const header = element("header", "candidate-card-header");
  const identity = element("div");
  identity.append(
    element("span", "candidate-rank", String(index + 1).padStart(2, "0")),
    element("p", "candidate-type", label(card.candidate_type)),
    element("h3", null, card.canonical_label),
  );
  const score = element("div", "discovery-score");
  score.append(
    element("span", null, "Discovery score"),
    element("strong", null, Number(card.discovery_score ?? 0).toFixed(1)),
    element("small", null, "ranking only"),
  );
  header.append(identity, score);

  const status = element("div", "candidate-status-row");
  status.append(
    element("span", "status-pill", label(card.lifecycle_status)),
    element("span", "review-badge", "Human review required"),
  );
  const reason = element("p", "candidate-why", card.why_surfaced);
  const metrics = element("div", "candidate-metrics");
  metrics.append(
    metricCell("Events", String(card.unique_events ?? 0), `${card.unique_documents ?? 0} documents`),
    metricCell(
      "Publishers",
      String(card.unique_publishers ?? 0),
      `${card.source_families ?? 0} source families`,
    ),
    metricCell(
      "Growth",
      card.growth == null ? "Unknown" : `${Math.round(card.growth * 100)}%`,
      card.growth == null ? "baseline unavailable" : "vs comparable baseline",
    ),
    metricCell(
      "Persistence",
      card.persistence == null ? "Unknown" : percent(card.persistence),
      "cross-week evidence",
    ),
    metricCell("Duplicate share", percent(card.duplicate_concentration), "event concentration"),
    metricCell("Sampling", percent(card.sampling_completeness), "NYC editorial frame"),
  );

  const gates = element("div", "candidate-gates");
  gates.append(element("h4", null, "Why it has not advanced"));
  const gateList = element("ul");
  const reasons = card.failure_reasons || [];
  for (const reasonText of reasons.length ? reasons : ["No validation gate currently failed."]) {
    gateList.append(element("li", null, label(reasonText)));
  }
  gates.append(gateList);

  const footer = element("footer", "candidate-card-footer");
  footer.append(
    element("span", null, `Evidence coverage: ${confidenceLabel(card.trend_confidence)}`),
    element("span", null, `Week ending ${readableDate(card.week_end)}`),
  );
  article.append(header, status, reason, metrics, gates, candidateEvidence(card), footer);
  return article;
}

function renderDiscovery() {
  const copy = PAGE_COPY[STATE.view];
  document.querySelector("#view-kicker").textContent = copy.kicker;
  document.querySelector("#discovery-heading").textContent = copy.heading;
  document.querySelector("#view-description").textContent = copy.description;
  const cards = cardsForView();
  document.querySelector("#candidate-count").textContent = String(cards.length);
  const grid = document.querySelector("#candidate-grid");
  grid.replaceChildren(...cards.map(candidateCard));
  document.querySelector("#candidate-empty").hidden = cards.length > 0;
}

function latestMonitoringCard() {
  const rows = STATE.latest
    .filter((row) => row.trend_id === STATE.selected)
    .sort((left, right) => String(right.week_end).localeCompare(String(left.week_end)));
  return rows.find((row) => row.geography_id === "NYC") || rows[0];
}

function renderCatalog() {
  const root = document.querySelector("#trend-catalog");
  root.replaceChildren();
  for (const topic of STATE.catalog) {
    const button = element(
      "button",
      `trend-choice${topic.trend_id === STATE.selected ? " selected" : ""}`,
    );
    button.type = "button";
    button.append(
      element("strong", null, topic.label),
      element(
        "span",
        null,
        topic.card_id
          ? `${readableDate(topic.week_end)} · ${label(topic.decision_readiness)}`
          : "Awaiting first eligible run",
      ),
      element("small", null, label(topic.tracking_status)),
    );
    button.addEventListener("click", () => {
      STATE.selected = topic.trend_id;
      renderMonitoring();
    });
    root.append(button);
  }
}

function signal(root, number, title, status, metric, body, unknown = false) {
  const article = element("article", "signal-card");
  const statusNode = element("span", `status-pill${unknown ? " unknown" : ""}`, label(status));
  article.append(
    element("div", "number", number),
    element("h3", null, title),
    statusNode,
    element("div", "metric", metric),
    element("p", null, body),
  );
  root.append(article);
}

function confidence(root, name, value) {
  const row = element("div", "confidence-row");
  const track = element("div", "confidence-track");
  const fill = element("div", "confidence-fill");
  fill.style.width = `${Math.round(Number(value || 0) * 100)}%`;
  track.append(fill);
  row.append(
    element("span", null, name),
    track,
    element("strong", null, confidenceLabel(value)),
  );
  root.append(row);
}

function renderList(id, items) {
  const root = document.querySelector(`#${id}`);
  root.replaceChildren(...(items || []).map((item) => element("li", null, item)));
}

function renderEvidence(rows) {
  const root = document.querySelector("#evidence-list");
  root.replaceChildren();
  for (const evidence of rows || []) {
    const article = element("article", "evidence-item");
    const copy = element("div");
    copy.append(
      element("h3", null, evidence.title),
      element(
        "p",
        null,
        [evidence.source, readableDate(evidence.published_at), evidence.scope]
          .filter(Boolean)
          .join(" · "),
      ),
    );
    const href = safeLink(evidence.url);
    const link = element("a", "evidence-link", "Open source ↗");
    if (href) {
      link.href = href;
      link.target = "_blank";
      link.rel = "noopener noreferrer";
    } else {
      link.removeAttribute("href");
      link.textContent = "Source unavailable";
    }
    article.append(
      element("div", "type", label(evidence.dimension || evidence.evidence_type)),
      copy,
      link,
    );
    root.append(article);
  }
}

async function monitoringHistory(topicId, geographyId) {
  if (STATE.monitoringSource !== "live monitoring API") {
    return STATE.latest.filter(
      (row) => row.trend_id === topicId && row.geography_id === geographyId,
    );
  }
  const query = new URLSearchParams({
    select: "*",
    trend_id: `eq.${topicId}`,
    geography_id: `eq.${geographyId}`,
    order: "week_end.asc",
  });
  return view("market_trend_history_api", query.toString());
}

function historyChart(rows) {
  const root = document.querySelector("#history-chart");
  root.replaceChildren();
  if (!rows.length) {
    root.textContent = "No published weekly history yet.";
    return;
  }
  const values = rows.map((row) =>
    Number(
      (row.card_json?.attention_momentum || row.attention_momentum || {})
        .current_week_mentions ?? 0,
    ),
  );
  const maximum = Math.max(1, ...values);
  rows.forEach((row, index) => {
    const week = element("div", "history-week");
    const bar = element("div", "history-bar");
    bar.style.height = `${18 + (values[index] / maximum) * 82}px`;
    bar.title = `${values[index]} eligible mention(s)`;
    week.append(
      element("strong", null, String(values[index])),
      bar,
      element("span", null, shortDate(row.week_end)),
    );
    root.append(week);
  });
  document.querySelector("#history-note").textContent =
    rows.length < 12
      ? `${rows.length} completed snapshot week(s); at least 12 are required for persistence.`
      : `${rows.length} completed weekly runs available.`;
}

function renderMonitoringCard(wrapper) {
  const card = wrapper.card_json || wrapper;
  document.querySelector("#headline").textContent = card.headline;
  document.querySelector("#scope-line").textContent =
    `${card.entity.name} · ${card.geography.name} (${card.geography.code}) · week ending ${readableDate(card.week_end || card.as_of)}`;
  document.querySelector("#refresh-line").textContent =
    `${STATE.monitoringSource} · refreshed ${STATE.refreshedAt.toLocaleTimeString()}`;
  document.querySelector("#readiness strong").textContent = label(
    card.decision_readiness || card.market_opportunity_status,
  );
  document.querySelector("#why-it-matters").textContent = card.why_it_matters;

  const grid = document.querySelector("#signal-grid");
  grid.replaceChildren();
  const supply = card.supply_activity;
  const attention = card.attention_momentum || {};
  const menu = card.menu_adoption;
  signal(
    grid,
    "01",
    "Supply activity",
    supply?.status || "not available",
    supply ? String(supply.current_30d_issuances ?? supply.current_value ?? "—") : "Not measured",
    supply?.scope || "No topic-specific weekly supply series is available.",
    !supply,
  );
  signal(
    grid,
    "02",
    "Media attention",
    attention.status,
    `${attention.current_week_mentions ?? attention.observed_current_mentions ?? 0} this week`,
    `${attention.scope || "NYC topic feeds."} Baseline per week: ${attention.baseline_per_week ?? attention.baseline_normalized_to_current_window ?? "unknown"}.`,
    attention.value == null,
  );
  signal(
    grid,
    "03",
    "Menu adoption",
    menu?.status || "not available",
    menu ? `${menu.current_confirmed_official_pages ?? "—"} pages` : "Not measured",
    menu?.scope || "Comparable longitudinal menu snapshots are not yet available.",
    !menu || menu.change == null,
  );
  signal(
    grid,
    "04",
    "Consumer demand",
    card.consumer_demand == null ? "unknown" : "available",
    card.consumer_demand == null ? "No demand data" : "Measured",
    "Attention is not transaction, reservation, search-intent, or foot-traffic demand.",
    card.consumer_demand == null,
  );

  const confidenceGrid = document.querySelector("#confidence-grid");
  confidenceGrid.replaceChildren();
  confidence(confidenceGrid, "Data confidence", card.confidence.data_confidence);
  confidence(confidenceGrid, "Metric confidence", card.confidence.metric_confidence);
  confidence(
    confidenceGrid,
    "Business inference",
    card.confidence.business_inference_confidence,
  );
  renderList("actions", card.recommended_actions);
  renderList("limitations", card.limitations);
  renderEvidence(card.evidence);
  document.querySelector("#evidence-count").textContent =
    `${card.evidence?.length || 0} linked source records`;
  document.querySelector("#card-meta").textContent =
    `Card ${String(card.card_id || "unpublished").slice(0, 10)} · ${label(card.freshness_status || "snapshot")}`;
  renderSignalVisuals(card);
  monitoringHistory(card.trend_id || card.entity.key, card.geography.code)
    .then(historyChart)
    .catch(() => historyChart([]));
}

// Shared chart and map builders live with the restaurant tools; both pages
// are deployed side by side under tools/.
let sharedVisuals = null;
function loadSharedVisuals() {
  sharedVisuals ??= Promise.all([
    import("../restaurant/charts.js"),
    import("../restaurant/map.js"),
  ]).then(([charts, map]) => ({ ...charts, ...map }));
  return sharedVisuals;
}

const signedPercent = (value) =>
  value == null || !Number.isFinite(Number(value))
    ? "Not measured"
    : `${Number(value) > 0 ? "+" : ""}${Math.round(Number(value) * 100)}%`;

function signalDirectionRows(card) {
  const supply = card.supply_activity;
  const attention = card.attention_momentum || {};
  const menu = card.menu_adoption;
  const search = card.search_intent_momentum;
  const attentionChange = attention.observed_growth ?? attention.observed_mention_change ?? attention.value ?? null;
  const supplyChange = supply?.growth ?? supply?.supply_momentum ?? null;
  const searchChange = search?.growth ?? search?.value ?? null;
  return [
    { label: "Supply activity", value: supplyChange, display: signedPercent(supplyChange), note: supply?.scope },
    { label: "Media attention", value: attentionChange, display: signedPercent(attentionChange), note: attention.scope },
    { label: "Menu adoption", value: menu?.change ?? null, display: signedPercent(menu?.change), note: menu?.scope },
    { label: "Search intent", value: searchChange, display: signedPercent(searchChange), note: search?.scope },
    { label: "Consumer demand", value: null, display: "Not measured", note: "No transaction, reservation or foot-traffic data." },
  ];
}

async function renderSignalVisuals(card) {
  const direction = document.querySelector("#signal-direction");
  const locator = document.querySelector("#geo-locator");
  const caption = document.querySelector("#geo-caption");
  if (!direction || !locator) return;
  try {
    const visuals = await loadSharedVisuals();
    direction.replaceChildren(
      visuals.buildDivergingBars(signalDirectionRows(card), { label: "Signal change against baseline" }),
    );
    const boundaries = await visuals.loadNtaBoundaries();
    const geography = card.geography || {};
    const isNta = /^[A-Z]{2}\d{4}$/.test(String(geography.code || ""));
    const tracked = [
      ...new Set(
        STATE.latest
          .filter((row) => row.trend_id === (card.trend_id || STATE.selected))
          .map((row) => row.geography_id)
          .filter((code) => /^[A-Z]{2}\d{4}$/.test(String(code || ""))),
      ),
    ];
    const names = new Map(boundaries.features.map((feature) => [feature.properties.nta_code, feature.properties.nta_name]));
    locator.replaceChildren(
      visuals.buildLocatorSvg({
        boundaries,
        focusCodes: isNta ? [geography.code] : tracked,
        city: !isNta,
        zoomToFocus: isNta,
        width: 560,
        label: `Geography: ${geography.name || geography.code || "unknown"}`,
      }),
    );
    document.querySelector("#geo-heading").textContent = isNta
      ? `${geography.name} (${geography.code})`
      : `${geography.name || "New York City"}, citywide`;
    caption.textContent = isNta
      ? "Shaded: the 2020 NTA this card measures. Supply counts use this boundary; media attention remains NYC-wide."
      : tracked.length
        ? `This card covers the whole city. Also published at neighborhood level: ${tracked.map((code) => `${names.get(code) || code} (${code})`).join(", ")} (shaded).`
        : "This card covers the whole city; no neighborhood-level card is published for this topic yet.";
  } catch {
    direction.textContent = "Charts could not be loaded.";
    locator.replaceChildren();
    caption.textContent = "The neighborhood map could not be loaded.";
  }
}

function renderMonitoring() {
  renderCatalog();
  const wrapper = latestMonitoringCard();
  if (wrapper) {
    renderMonitoringCard(wrapper);
  } else {
    document.querySelector("#headline").textContent = "Awaiting the first eligible weekly run";
    document.querySelector("#scope-line").textContent =
      "No evidence-backed card has been published.";
  }
}

function renderTabs() {
  for (const button of document.querySelectorAll(".workspace-tab")) {
    const selected = button.dataset.view === STATE.view;
    button.classList.toggle("selected", selected);
    button.setAttribute("aria-current", selected ? "page" : "false");
  }
}

function render() {
  const monitored = STATE.view === "monitored";
  document.querySelector("#discovery-workspace").hidden = monitored;
  document.querySelector("#monitoring-workspace").hidden = !monitored;
  renderTabs();
  if (monitored) renderMonitoring();
  else renderDiscovery();
  const source = monitored ? STATE.monitoringSource : STATE.discoverySource;
  document.querySelector("#workspace-source").textContent =
    `${source} · refreshed ${STATE.refreshedAt.toLocaleTimeString()}`;
  document.querySelector("#live-indicator").lastChild.textContent =
    source.startsWith("live") ? " Live weekly API" : " Validated snapshot fallback";
}

function bindTabs() {
  for (const button of document.querySelectorAll(".workspace-tab")) {
    button.addEventListener("click", () => {
      STATE.view = button.dataset.view;
      render();
    });
  }
}

async function boot() {
  bindTabs();
  await load();
  render();
}

boot().catch(() => {
  document
    .querySelector("#workspace")
    .replaceChildren(document.querySelector("#error-template").content.cloneNode(true));
});

setInterval(
  () =>
    load()
      .then(render)
      .catch(() => {
        document.querySelector("#live-indicator").lastChild.textContent =
          " Refresh failed · showing last validated data";
      }),
  Math.max(1, Number(CONFIG.refreshMinutes || 5)) * 60_000,
);
