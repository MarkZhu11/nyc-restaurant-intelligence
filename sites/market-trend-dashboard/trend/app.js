import {
  STATUS_ARROW,
  VERDICT_LABEL,
  barGeometry,
  changeLabel,
  compactMoney,
  filterTopics,
  readableDate,
  safeLink,
  shortMonth,
  signalDetail,
  signedPercent,
  verdictCounts,
  verdictNote,
  verdictReason,
} from "./lib/board.mjs";

const DATA_URL = "./data/market_trend_board.json";
const SVG = "http://www.w3.org/2000/svg";
const STATE = { board: null, verdict: "all", kind: "all", open: null };

const SIGNAL_NAMES = { supply: "New openings", news: "News coverage", interest: "Public interest" };
const SOURCE_NAMES = {
  dohmh_openings: "DOHMH restaurant inspections",
  google_news: "Google News RSS",
  wikipedia_pageviews: "Wikipedia page views",
  nys_taxable_sales: "NYS taxable sales",
  sla_active_licenses: "NYS liquor licenses",
  city_record_rules: "City Record rule notices",
  federal_register: "Federal Register",
  nyc_council_legislation: "NYC Council legislation",
};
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

function el(tag, className, text) {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (text != null) node.textContent = text;
  return node;
}

function link(url, text, className) {
  const href = safeLink(url);
  if (!href) return el("span", className, text);
  const anchor = el("a", className, text);
  anchor.href = href;
  anchor.target = "_blank";
  anchor.rel = "noopener noreferrer";
  return anchor;
}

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
    el("span", null, "Updated every Monday"),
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
// 01 Market pulse
// ---------------------------------------------------------------------------

function pulseTile({ title, value, detail, note, chart }) {
  const article = el("article", "pulse-tile");
  article.append(el("h3", null, title), el("p", "pulse-value", value));
  if (detail) article.append(el("p", "pulse-detail", detail));
  if (chart) article.append(chart);
  if (note) article.append(el("p", "pulse-note", note));
  return article;
}

function renderPulse(pulse) {
  const grid = document.querySelector("#pulse-grid");
  const tiles = [];
  const sales = pulse.taxable_sales;
  if (sales) {
    const latest = sales.latest;
    tiles.push(
      pulseTile({
        title: "Restaurant taxable sales, latest quarter",
        value: compactMoney(latest.taxable_sales),
        detail: `${signedPercent(latest.yoy_change)} vs the same quarter a year earlier`,
        chart: barChart(
          sales.series.map((row) => row.taxable_sales),
          sales.series.map((row) => shortMonth(row.period_start)),
          { label: "NYC restaurant taxable sales by quarter", highlightFrom: sales.series.length - 1 },
        ),
        note: `${readableDate(latest.period_start)} to ${readableDate(latest.period_end)}${
          latest.status === "preliminary" ? ", preliminary" : ""
        }. NYS Department of Taxation and Finance.`,
      }),
    );
  }
  const openings = pulse.openings;
  if (openings) {
    tiles.push(
      pulseTile({
        title: "New restaurants, last 12 months",
        value: openings.last_12m.toLocaleString("en-US"),
        detail: `${openings.prior_12m.toLocaleString("en-US")} in the 12 months before`,
        chart: barChart(
          openings.series.map((row) => row.count),
          openings.series.map((row) => shortMonth(row.month)),
          { label: "New restaurants per month", highlightFrom: openings.series.length - 12 },
        ),
        note: "First pre-permit inspection by month. Only places still open are counted, so earlier months look lower.",
      }),
    );
  }
  const liquor = pulse.liquor_licenses;
  if (liquor) {
    tiles.push(
      pulseTile({
        title: "New food-service liquor licenses, last 12 months",
        value: liquor.last_12m.toLocaleString("en-US"),
        detail: `${liquor.prior_12m.toLocaleString("en-US")} in the 12 months before`,
        chart: barChart(
          liquor.series.map((row) => row.count),
          liquor.series.map((row) => shortMonth(row.month)),
          { label: "New food-service liquor licenses per month", highlightFrom: liquor.series.length - 12 },
        ),
        note: "Original issue date of licenses that are active today. NYS Liquor Authority.",
      }),
    );
  }
  grid.replaceChildren(...tiles);
}

// ---------------------------------------------------------------------------
// 02 Topic trends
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

  const lists = el("div", "detail-lists");
  const places = el("div");
  places.append(el("h4", null, "Newest places"));
  const placeList = el("ul", "plain-list");
  for (const place of supply.examples || []) {
    const item = el("li");
    const name = el("strong", null, place.name);
    name.setAttribute("data-no-i18n", "");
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
    if (!list.childElementCount) list.append(el("li", "muted", "No article in the last 6 weeks."));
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
  for (const button of document.querySelectorAll("[data-verdict], [data-kind]")) {
    button.addEventListener("click", () => {
      const field = button.dataset.verdict ? "verdict" : "kind";
      STATE[field] = button.dataset[field];
      for (const sibling of button.parentElement.querySelectorAll(".seg")) {
        sibling.classList.toggle("is-on", sibling === button);
        sibling.setAttribute("aria-pressed", String(sibling === button));
      }
      renderTopics();
    });
  }
}

// ---------------------------------------------------------------------------
// 03 Policy keywords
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

// ---------------------------------------------------------------------------
// 04 Method and sources
// ---------------------------------------------------------------------------

function table(headers, rows, className) {
  const wrap = el("div", "table-wrap");
  const tableNode = el("table", className);
  const head = el("thead");
  const headRow = el("tr");
  for (const header of headers) headRow.append(el("th", null, header));
  head.append(headRow);
  const body = el("tbody");
  for (const cells of rows) {
    const tr = el("tr");
    for (const cell of cells) {
      const td = el("td");
      if (cell instanceof Node) td.append(cell);
      else td.textContent = cell ?? "—";
      tr.append(td);
    }
    body.append(tr);
  }
  tableNode.append(head, body);
  wrap.append(tableNode);
  return wrap;
}

function renderMethod(board) {
  const t = board.thresholds;
  const w = board.windows;
  document.querySelector("#rules-table").replaceChildren(
    table(
      ["Signal", "Compares", "Up at", "Down at", "Minimum"],
      [
        [
          "New openings",
          `Share of new NYC restaurants, last ${w.openings_months} months vs the ${w.openings_months} before`,
          changeLabel(t.supply.up),
          changeLabel(t.supply.down),
          `${t.supply.min_openings} new places`,
        ],
        [
          "News coverage",
          `Google News articles, last ${w.news_days / 7} weeks vs the ${w.news_days / 7} before, against the typical topic`,
          changeLabel(t.news.up),
          changeLabel(t.news.down),
          `${t.news.min_articles} articles`,
        ],
        [
          "Public interest",
          `Wikipedia views, last ${w.interest_months} months vs a year earlier, against the typical topic`,
          changeLabel(t.interest.up),
          changeLabel(t.interest.down),
          `${t.interest.min_prior_views.toLocaleString("en-US")} views`,
        ],
      ],
      "rules",
    ),
  );
  document.querySelector("#sources-table").replaceChildren(
    el("h3", null, "Sources"),
    table(
      ["Source", "Used for", "Records", "As of"],
      board.sources
        .filter((source) => source.status === "loaded")
        .map((source) => [
          link(source.url, SOURCE_NAMES[source.id] ?? source.title),
          source.used_for,
          source.records == null ? "—" : Number(source.records).toLocaleString("en-US"),
          readableDate(source.as_of),
        ]),
      "sources",
    ),
  );
}

function render() {
  const board = STATE.board;
  setAsOf(board);
  renderPulse(board.pulse);
  renderTopics();
  renderPolicy(board.policy);
  renderMethod(board);
}

async function boot() {
  bindFilters();
  const response = await fetch(DATA_URL);
  if (!response.ok) throw new Error(`${DATA_URL} ${response.status}`);
  STATE.board = await response.json();
  render();
}

boot().catch(() => {
  document.querySelector("#as-of").textContent = "";
  document.querySelector("#workspace").replaceChildren(document.querySelector("#error-template").content.cloneNode(true));
});
