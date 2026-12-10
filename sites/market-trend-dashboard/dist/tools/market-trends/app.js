import {
  DISCOVERY_LABEL,
  STATUS_ARROW,
  VERDICT_LABEL,
  barGeometry,
  changeLabel,
  compactMoney,
  discoveryChange,
  discoveryCounts,
  filterDiscovery,
  filterTopics,
  readableDate,
  shortMonth,
  signalDetail,
  signedPercent,
  verdictCounts,
  verdictNote,
  verdictReason,
} from "./lib/board.mjs";
import { bilingual, el, link, raw } from "./lib/dom.mjs";
import { downloadCsv, toCsv } from "./lib/csv.mjs";
import { NEWS_COLUMNS, NEWS_PERIODS, fetchAllNews, newsFilename, topicOptions } from "./lib/news-download.mjs";

const DATA_URL = "./data/market_trend_board.json";
const SVG = "http://www.w3.org/2000/svg";
const STATE = { board: null, view: "discover", discover: "all", verdict: "all", kind: "all", open: null };
const VIEWS = ["discover", "watchlist", "policy"];

const SIGNAL_NAMES = { supply: "New openings", news: "News coverage", interest: "Public interest" };
const STAGE_LABEL = {
  proposed: "Proposed",
  adopted: "Adopted",
  planned: "Planned",
  notice: "Notice",
  schedule_change: "Schedule change",
  in_committee: "In committee",
  enacted: "Enacted",
  filed: "Filed",
};

function svgNode(tag, attributes = {}) {
  const node = document.createElementNS(SVG, tag);
  for (const [key, value] of Object.entries(attributes)) node.setAttribute(key, String(value));
  return node;
}

// Small bar chart; the first and last labels anchor the time axis.
function barChart(values, labels, { label, width = 260, height = 64, highlightFrom = null } = {}) {
  const figure = el("figure", "mini-chart");
  const svg = svgNode("svg", { viewBox: `0 0 ${width} ${height + 18}`, role: "img", "aria-label": label });
  const bars = barGeometry(values, { width, height });
  bars.forEach((bar, index) => {
    const rect = svgNode("rect", {
      x: bar.x.toFixed(1),
      y: bar.y.toFixed(1),
      width: bar.width.toFixed(1),
      height: bar.height.toFixed(1),
      rx: 1.5,
      class: highlightFrom != null && index >= highlightFrom ? "bar is-recent" : "bar",
    });
    const title = svgNode("title");
    title.textContent = `${labels[index] ?? ""}: ${bar.value == null ? "no data" : bar.value.toLocaleString("en-US")}`;
    rect.append(title);
    svg.append(rect);
  });
  svg.append(svgNode("line", { x1: 0, x2: width, y1: height + 0.5, y2: height + 0.5, class: "axis" }));
  const first = svgNode("text", { x: 0, y: height + 14, class: "tick" });
  first.textContent = labels[0] ?? "";
  const last = svgNode("text", { x: width, y: height + 14, class: "tick", "text-anchor": "end" });
  last.textContent = labels.at(-1) ?? "";
  svg.append(first, last);
  figure.append(svg);
  return figure;
}

function setAsOf(board) {
  const counts = verdictCounts(board.topics);
  document.querySelector("#as-of").replaceChildren(
    el("span", null, `Data as of ${readableDate(board.as_of)}`),
    el("span", "dot", " · "),
    el("span", null, "Updated every morning"),
    el("span", "dot", " · "),
    el("span", "count-rising", `${counts.rising} rising`),
    el("span", "dot", " · "),
    el("span", "count-steady", `${counts.steady} steady`),
    el("span", "dot", " · "),
    el("span", "count-cooling", `${counts.cooling} cooling`),
  );
  document.querySelector("#footer-meta").textContent = `Market Trends data as of ${readableDate(board.as_of)}`;
}

// ---------------------------------------------------------------------------
// Market at a glance: three numbers, no charts (the tabs carry the detail)
// ---------------------------------------------------------------------------

function stat(label, value, detail) {
  const item = el("div", "pulse-stat");
  item.append(el("span", "pulse-label", label), el("strong", "pulse-value", value));
  if (detail) item.append(el("span", "pulse-detail", detail));
  return item;
}

function renderPulse(pulse) {
  const items = [];
  const sales = pulse.taxable_sales;
  if (sales) {
    items.push(stat("Restaurant sales, latest quarter", compactMoney(sales.latest.taxable_sales), `${signedPercent(sales.latest.yoy_change)} vs a year earlier`));
  }
  if (pulse.openings) {
    items.push(stat("New restaurants, last 12 months", pulse.openings.last_12m.toLocaleString("en-US"), `${pulse.openings.prior_12m.toLocaleString("en-US")} in the 12 months before`));
  }
  if (pulse.liquor_licenses) {
    items.push(stat("New liquor licenses, last 12 months", pulse.liquor_licenses.last_12m.toLocaleString("en-US"), `${pulse.liquor_licenses.prior_12m.toLocaleString("en-US")} in the 12 months before`));
  }
  document.querySelector("#pulse-strip").replaceChildren(...items);
}

// ---------------------------------------------------------------------------
// Discover
// ---------------------------------------------------------------------------

function renderSummary(discovery) {
  const box = document.querySelector("#ai-summary");
  const summary = discovery.summary;
  const head = el("header");
  head.append(el("h2", null, "This week in NYC food"));
  if (summary.written_by === "ai") head.append(el("span", "ai-tag", "AI summary"));
  const [from, to] = discovery.windows.recent;
  const note =
    summary.written_by === "ai"
      ? `Written by AI (${summary.model}) from ${discovery.documents.recent} headlines, ${readableDate(from)} to ${readableDate(to)}. The topics below link to the articles.`
      : `Built from the counts below: ${discovery.documents.recent} headlines, ${readableDate(from)} to ${readableDate(to)}.`;
  box.replaceChildren(head, bilingual("p", "ai-text", summary.summary_en, summary.summary_zh), el("p", "footnote", note));
}

function openWatchlist(topicId) {
  STATE.open = topicId;
  STATE.verdict = "all";
  STATE.kind = "all";
  for (const button of document.querySelectorAll("[data-verdict], [data-kind]")) {
    const on = button.dataset.verdict === "all" || button.dataset.kind === "all";
    button.classList.toggle("is-on", on);
    button.setAttribute("aria-pressed", String(on));
  }
  showView("watchlist");
  renderTopics();
  document.querySelector(`#detail-${CSS.escape(topicId)}`)?.scrollIntoView({ block: "center" });
}

function discoverCard(row) {
  const card = el("article", `discover-card is-${row.status}`);
  const head = el("header");
  head.append(raw("h3", null, row.name), el("span", `status-pill is-${row.status}`, DISCOVERY_LABEL[row.status]));
  if (row.found_by === "ai") head.append(el("span", "ai-tag", "Found by AI"));
  card.append(head);
  if (row.why_en) card.append(bilingual("p", "why", row.why_en, row.why_zh));
  card.append(el("p", "counts", discoveryCounts(row)));
  const change = discoveryChange(row);
  if (change) card.append(el("p", "change", change));
  if (row.new_places) {
    card.append(el("p", "places", `${row.new_places} new ${row.new_places === 1 ? "place" : "places"} with this in the name, last 8 weeks`));
  }
  const watched = row.watchlist_id && STATE.board.topics.find((topic) => topic.id === row.watchlist_id);
  if (watched) {
    const button = el("button", "watch-link", `On the watchlist: ${VERDICT_LABEL[watched.verdict]}`);
    button.type = "button";
    button.addEventListener("click", () => openWatchlist(watched.id));
    card.append(button);
  }
  const list = el("ul", "plain-list headlines");
  for (const item of row.headlines.slice(0, 3)) {
    const li = el("li");
    const anchor = link(item.url, item.title, "headline");
    anchor.setAttribute("data-no-i18n", "");
    const meta = raw("span", "muted", ` · ${item.publisher ?? ""} · `);
    li.append(anchor, meta, el("span", "muted", readableDate(item.published_at)));
    list.append(li);
  }
  card.append(list);
  return card;
}

function renderDiscover() {
  const discovery = STATE.board.discovery;
  const grid = document.querySelector("#discover-grid");
  if (!discovery) {
    document.querySelector("#ai-summary").replaceChildren(el("p", "muted", "New topics will appear after the next daily refresh."));
    grid.replaceChildren();
    return;
  }
  renderSummary(discovery);
  const rows = filterDiscovery(discovery.topics, STATE.discover);
  grid.replaceChildren(...(rows.length ? rows.map(discoverCard) : [el("p", "empty", "No topic matches this filter.")]));
}

// ---------------------------------------------------------------------------
// Watchlist
// ---------------------------------------------------------------------------

function signalCell(key, signal) {
  const cell = el("span", "signal-cell");
  cell.setAttribute("role", "cell");
  const status = signal?.status ?? null;
  const head = el("span", `signal-head ${status ? `is-${status}` : "is-none"}`);
  head.append(
    el("span", "arrow", status ? STATUS_ARROW[status] : "—"),
    el("span", "change", status ? changeLabel(signal.value) : ""),
  );
  head.setAttribute("aria-label", `${SIGNAL_NAMES[key]}: ${status ?? "not counted"} ${status ? changeLabel(signal.value) : ""}`);
  cell.append(el("span", "cell-label", SIGNAL_NAMES[key]), head, el("small", null, signalDetail(key, signal)));
  return cell;
}

function detailChart(title, chart) {
  const box = el("div", "detail-chart");
  box.append(el("h4", null, title), chart);
  return box;
}

function topicDetail(topic) {
  const detail = el("div", "topic-detail");
  detail.id = `detail-${topic.id}`;
  detail.append(el("p", "detail-reason", `Why ${VERDICT_LABEL[topic.verdict].toLowerCase()}: ${verdictReason(topic) || "no signal moved past its threshold"}.`));
  const charts = el("div", "detail-charts");
  const supply = topic.signals.supply;
  charts.append(
    detailChart(
      "New openings per month",
      barChart(
        supply.series.map((row) => row.count),
        supply.series.map((row) => shortMonth(row.month)),
        { label: `${topic.label}: new openings per month`, highlightFrom: supply.series.length - 12 },
      ),
    ),
  );
  const news = topic.signals.news;
  if (news) {
    charts.append(
      detailChart(
        "News articles per week",
        barChart(
          news.series.map((row) => row.count),
          news.series.map((row) => readableDate(row.week_start).replace(/, \d{4}$/, "")),
          { label: `${topic.label}: news articles per week`, highlightFrom: Math.floor(news.series.length / 2) },
        ),
      ),
    );
  }
  const interest = topic.signals.interest;
  if (interest) {
    charts.append(
      detailChart(
        "Wikipedia views per month",
        barChart(
          interest.series.map((row) => row.views),
          interest.series.map((row) => shortMonth(row.month)),
          { label: `${topic.label}: Wikipedia views per month`, highlightFrom: interest.series.length - 3 },
        ),
      ),
    );
  }
  detail.append(charts, el("p", "chart-key", "Darker bars are the recent period that is compared with the earlier one."));
  const base = STATE.board.board_baselines || {};
  if (base.news != null || base.interest != null) {
    const note = el("p", "chart-key");
    note.append(
      `News and interest are compared with the typical topic (news ${changeLabel(base.news)}, interest ${changeLabel(base.interest)}). `,
    );
    const more = el("a", null, "How we judge trends");
    more.href = "./method.html";
    note.append(more);
    detail.append(note);
  }

  const lists = el("div", "detail-lists");
  const places = el("div");
  places.append(el("h4", null, "Newest places"));
  const placeList = el("ul", "plain-list");
  for (const place of supply.examples || []) {
    const item = el("li");
    const name = raw("strong", null, place.name);
    item.append(name, el("span", "muted", ` · ${place.borough ?? ""} · ${readableDate(place.opened)}`));
    placeList.append(item);
  }
  if (!placeList.childElementCount) placeList.append(el("li", "muted", "No new place in the last 12 months."));
  places.append(placeList);
  const rule = topic.dohmh_cuisine
    ? `Matched by DOHMH cuisine "${topic.dohmh_cuisine}".`
    : `Matched by name keywords: ${topic.match_rules.flatMap((r) => r.name_any || []).join(", ")}.`;
  places.append(el("p", "footnote", rule));
  lists.append(places);

  if (news) {
    const headlines = el("div");
    headlines.append(el("h4", null, "Latest headlines"));
    const list = el("ul", "plain-list");
    for (const item of news.headlines || []) {
      const row = el("li");
      const anchor = link(item.url, item.title, "headline");
      anchor.setAttribute("data-no-i18n", "");
      row.append(anchor, el("span", "muted", ` · ${item.publisher ?? ""} · ${readableDate(item.published_at)}`));
      list.append(row);
    }
    if (!list.childElementCount) list.append(el("li", "muted", "No article in the last 2 weeks."));
    headlines.append(list, el("p", "footnote", `Google News search: "${news.query}"`));
    lists.append(headlines);
  }
  if (interest) {
    const wiki = el("p", "footnote");
    wiki.append("Public interest: ", link(interest.article_url, `Wikipedia article "${interest.article.replaceAll("_", " ")}"`));
    lists.append(wiki);
  }
  detail.append(lists);
  return detail;
}

function renderTopics() {
  const root = document.querySelector("#topic-rows");
  const topics = filterTopics(STATE.board.topics, STATE);
  const rows = [];
  for (const topic of topics) {
    const row = el("div", `topic-row${STATE.open === topic.id ? " is-open" : ""}`);
    row.setAttribute("role", "row");
    const name = el("button", "topic-name");
    name.type = "button";
    name.setAttribute("aria-expanded", String(STATE.open === topic.id));
    name.setAttribute("aria-controls", `detail-${topic.id}`);
    name.append(el("strong", null, topic.label), el("small", null, topic.kind === "cuisine" ? "Cuisine" : "Concept"));
    // The button keeps keyboard access; a click anywhere on the row opens it too.
    row.addEventListener("click", (event) => {
      if (event.target.closest("a")) return;
      STATE.open = STATE.open === topic.id ? null : topic.id;
      renderTopics();
    });
    const nameCell = el("span", "topic-cell");
    nameCell.setAttribute("role", "rowheader");
    nameCell.append(name);
    const verdictCell = el("span", "verdict-cell");
    verdictCell.setAttribute("role", "cell");
    verdictCell.append(
      el("span", `verdict-pill is-${topic.verdict}`, VERDICT_LABEL[topic.verdict]),
      el("small", null, verdictNote(topic)),
    );
    row.append(
      nameCell,
      verdictCell,
      signalCell("supply", topic.signals.supply),
      signalCell("news", topic.signals.news),
      signalCell("interest", topic.signals.interest),
    );
    rows.push(row);
    if (STATE.open === topic.id) rows.push(topicDetail(topic));
  }
  if (!rows.length) rows.push(el("p", "empty", "No topic matches this filter."));
  root.replaceChildren(...rows);
}

function bindFilters() {
  for (const button of document.querySelectorAll("[data-verdict], [data-kind], [data-discover]")) {
    button.addEventListener("click", () => {
      const field = ["verdict", "kind", "discover"].find((key) => button.dataset[key]);
      STATE[field] = button.dataset[field];
      for (const sibling of button.parentElement.querySelectorAll(".seg")) {
        sibling.classList.toggle("is-on", sibling === button);
        sibling.setAttribute("aria-pressed", String(sibling === button));
      }
      if (field === "discover") renderDiscover();
      else renderTopics();
    });
  }
}

function showView(view, { updateHash = true } = {}) {
  STATE.view = VIEWS.includes(view) ? view : "discover";
  for (const tab of document.querySelectorAll("[data-view]")) {
    const on = tab.dataset.view === STATE.view;
    tab.classList.toggle("is-on", on);
    tab.setAttribute("aria-selected", String(on));
    tab.tabIndex = on ? 0 : -1;
  }
  for (const name of VIEWS) document.querySelector(`#view-${name}`).hidden = name !== STATE.view;
  if (updateHash) history.replaceState(null, "", `#${STATE.view}`);
}

function bindTabs() {
  const tabs = [...document.querySelectorAll("[data-view]")];
  for (const tab of tabs) {
    tab.addEventListener("click", () => showView(tab.dataset.view));
    tab.addEventListener("keydown", (event) => {
      const step = { ArrowRight: 1, ArrowLeft: -1 }[event.key];
      if (!step) return;
      const next = tabs[(tabs.indexOf(tab) + step + tabs.length) % tabs.length];
      showView(next.dataset.view);
      next.focus();
    });
  }
  showView(location.hash.slice(1), { updateHash: false });
}

// ---------------------------------------------------------------------------
// Policy keywords
// ---------------------------------------------------------------------------

function renderPolicy(policy) {
  const bySource = policy.documents_by_source_12m || {};
  document.querySelector("#policy-summary").replaceChildren(
    el("strong", null, String(policy.documents_12m)),
    el("span", null, " restaurant-related policy documents in the last 12 months"),
    el("span", "muted", ` (City Record ${bySource.city_record_rules ?? 0}, Federal Register ${bySource.federal_register ?? 0}${
      bySource.nyc_council_legislation ? `, NYC Council ${bySource.nyc_council_legislation}` : ""
    })`),
  );

  const terms = document.querySelector("#policy-terms");
  const max = Math.max(1, ...policy.top_terms.map((term) => term.documents));
  terms.replaceChildren(
    ...policy.top_terms.map((term) => {
      const row = el("div", "term-row");
      const bar = el("span", "term-bar");
      bar.style.setProperty("--w", `${(term.documents / max) * 100}%`);
      const name = el("span", "term-name", term.term);
      name.setAttribute("data-no-i18n", "");
      row.append(name, bar, el("span", "term-count", String(term.documents)));
      return row;
    }),
  );
  if (!policy.top_terms.length) terms.append(el("p", "muted", "No policy document matched in the last 12 months."));

  const themes = document.querySelector("#policy-themes");
  themes.replaceChildren(
    ...policy.themes
      .filter((theme) => theme.documents_12m > 0)
      .map((theme) => {
        const card = el("article", "theme-card");
        const head = el("header");
        const change = theme.documents_12m - theme.documents_prior_12m;
        head.append(
          el("h3", null, theme.label),
          el("p", "theme-count", `${theme.documents_12m} documents`),
          el("small", null, `${change >= 0 ? "+" : ""}${change} vs the 12 months before`),
        );
        card.append(head);
        if (theme.open_for_comment) {
          card.append(el("p", "comment-badge", `${theme.open_for_comment} open for public comment`));
        }
        const chips = el("p", "chips");
        for (const term of theme.top_terms) {
          const chip = el("span", "chip", `${term.term} · ${term.documents}`);
          chip.setAttribute("data-no-i18n", "");
          chips.append(chip);
        }
        card.append(chips);
        const list = el("ul", "doc-list");
        for (const doc of theme.latest) {
          const item = el("li");
          const title = link(doc.url, doc.title, "doc-title");
          title.setAttribute("data-no-i18n", "");
          const meta = el("small", "muted");
          meta.append(
            el("span", "stage", STAGE_LABEL[doc.stage] ?? "Notice"),
            el("span", null, ` · ${readableDate(doc.published_date)}`),
          );
          const agency = el("span", null, ` · ${doc.agency ?? ""}`);
          agency.setAttribute("data-no-i18n", "");
          meta.append(agency);
          if (doc.comment_deadline) meta.append(el("span", null, ` · comments until ${readableDate(doc.comment_deadline)}`));
          item.append(title, meta);
          list.append(item);
        }
        card.append(list);
        return card;
      }),
  );
}

function render() {
  const board = STATE.board;
  setAsOf(board);
  renderPulse(board.pulse);
  renderDiscover();
  renderTopics();
  renderPolicy(board.policy);
}

// ── Signed-in news download ────────────────────────────────────────────
// Sign-in lives in the restaurant tools (lib/auth.mjs, deployed side by side in dist).
// Without it, or before Supabase Auth is configured, the panel says so and offers nothing.
const AUTH_MODULE = "../restaurant/lib/auth.mjs";
const AUTH_CONFIG_MODULE = "../restaurant/lib/auth-config.mjs";

function fillNewsForm(board) {
  const days = document.querySelector("#news-days");
  days.replaceChildren(
    ...NEWS_PERIODS.map(({ days: value, label }) => {
      const option = el("option", null, label);
      option.value = String(value);
      return option;
    }),
  );
  const topic = document.querySelector("#news-topic");
  const { discover, watch } = topicOptions(board);
  for (const [label, options] of [["Discover", discover], ["Watchlist", watch]]) {
    if (!options.length) continue;
    const group = el("optgroup");
    group.label = label;
    group.append(
      ...options.map(({ value, label: text }) => {
        const option = raw("option", null, text);
        option.value = value;
        return option;
      }),
    );
    topic.append(group);
  }
}

function showNewsGate(state, auth) {
  const gate = document.querySelector("#news-download-gate");
  const form = document.querySelector("#news-download-form");
  form.hidden = state !== "signed-in";
  gate.hidden = state === "signed-in";
  if (state === "signed-out") {
    const signIn = el("a", null, "Sign in");
    signIn.href = auth.signInUrl(location.pathname + location.search + location.hash);
    gate.replaceChildren(
      signIn,
      document.createTextNode(" to download the news list."),
      el("span", "news-gate-note", "Everything else on this page works without an account."),
    );
  } else if (state === "unavailable") {
    gate.textContent = "News download opens once sign-in is available on this site.";
  }
}

async function downloadNews(auth, supabaseUrl, form) {
  const status = document.querySelector("#news-download-status");
  const button = form.querySelector("button");
  const data = new FormData(form);
  const days = Number(data.get("days")) || 14;
  const topic = String(data.get("topic") || "");
  const format = data.get("format") === "json" ? "json" : "csv";
  button.disabled = true;
  status.textContent = "Preparing the download…";
  try {
    const headers = await auth.authHeaders();
    if (!headers?.Authorization) {
      showNewsGate("signed-out", auth);
      status.textContent = "Your session ended. Sign in again to download.";
      return;
    }
    const fetchPage = async (url) => {
      const response = await fetch(url, { headers });
      if (response.status === 401 || response.status === 403) throw new Error("auth");
      if (!response.ok) throw new Error(String(response.status));
      return response.json();
    };
    const { rows, truncated } = await fetchAllNews(fetchPage, supabaseUrl, { days, topic });
    const name = newsFilename(days, topic, format);
    if (format === "json") {
      const payload = {
        source: "NYC Restaurant Intelligence · Market trends",
        period_days: days,
        topic: topic || null,
        downloaded_at: new Date().toISOString(),
        truncated,
        articles: rows,
      };
      const blob = new Blob([JSON.stringify(payload, null, 1)], { type: "application/json" });
      const anchor = el("a");
      anchor.href = URL.createObjectURL(blob);
      anchor.download = name;
      document.body.append(anchor);
      anchor.click();
      anchor.remove();
      setTimeout(() => URL.revokeObjectURL(anchor.href), 0);
    } else {
      downloadCsv(name, toCsv(rows, NEWS_COLUMNS));
    }
    status.textContent = rows.length
      ? `Downloaded ${rows.length} headlines${truncated ? " (first 20,000 only)" : ""}.`
      : "No headlines match this period and topic yet.";
  } catch (error) {
    status.textContent =
      error?.message === "auth"
        ? "Your session ended. Sign in again to download."
        : "The news list could not be downloaded. Try again later.";
  } finally {
    button.disabled = false;
  }
}

async function mountNewsDownload(board) {
  fillNewsForm(board);
  let auth;
  let supabaseUrl;
  try {
    [{ auth }, { SUPABASE_URL: supabaseUrl }] = await Promise.all([
      import(AUTH_MODULE),
      import(AUTH_CONFIG_MODULE),
    ]);
  } catch {
    showNewsGate("unavailable");
    return;
  }
  if (!auth || !supabaseUrl) {
    showNewsGate("unavailable");
    return;
  }
  const update = (session) =>
    showNewsGate(
      auth.configured === false || document.documentElement.dataset.authState === "disabled"
        ? "unavailable"
        : session
          ? "signed-in"
          : "signed-out",
      auth,
    );
  update(auth.getSession());
  auth.onAuthChange(update);
  document.addEventListener("ri:auth", () => update(auth.getSession()));
  document.querySelector("#news-download-form").addEventListener("submit", (event) => {
    event.preventDefault();
    downloadNews(auth, supabaseUrl, event.currentTarget);
  });
}

async function boot() {
  bindTabs();
  bindFilters();
  const response = await fetch(DATA_URL);
  if (!response.ok) throw new Error(`${DATA_URL} ${response.status}`);
  STATE.board = await response.json();
  render();
  mountNewsDownload(STATE.board).catch(() => showNewsGate("unavailable"));
}

boot().catch(() => {
  document.querySelector("#as-of").textContent = "";
  document.querySelector("#workspace").replaceChildren(document.querySelector("#error-template").content.cloneNode(true));
});
