import { changeLabel, readableDate } from "./lib/board.mjs";
import { el, link, table } from "./lib/dom.mjs";

const DATA_URL = "./data/market_trend_board.json";
const SOURCE_NAMES = {
  dohmh_openings: "DOHMH restaurant inspections",
  google_news: "Google News RSS",
  wikipedia_pageviews: "Wikipedia page views",
  food_media_rss: "NYC food media RSS",
  ai_summary: "AI weekly summary",
  nys_taxable_sales: "NYS taxable sales",
  sla_active_licenses: "NYS liquor licenses",
  city_record_rules: "City Record rule notices",
  federal_register: "Federal Register",
  nyc_council_legislation: "NYC Council legislation",
};

function render(board) {
  const t = board.thresholds;
  const w = board.windows;
  const newsWeeks = Math.round(w.news_days / 7);
  document.querySelector("#as-of").textContent = `Data as of ${readableDate(board.as_of)}`;
  document.querySelector("#footer-meta").textContent = `Market Trends data as of ${readableDate(board.as_of)}`;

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
          `Google News articles, last ${newsWeeks} weeks vs the ${newsWeeks} before, against the typical topic`,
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
  const base = board.board_baselines || {};
  if (base.news != null || base.interest != null) {
    document.querySelector("#baselines").textContent =
      `This run the typical topic changed ${changeLabel(base.news)} in news and ${changeLabel(base.interest)} in Wikipedia views; each topic is measured against that.`;
  }

  const discovery = board.discovery;
  if (discovery) {
    const d = discovery.documents;
    document.querySelector("#discover-rules").replaceChildren(
      el("p", "footnote", `This run: ${d.recent} headlines in the last 2 weeks and ${d.baseline} in the 4 weeks before, from ${d.publishers} publishers.`),
    );
    const summary = discovery.summary;
    document.querySelector("#ai-model").textContent =
      summary.written_by === "ai"
        ? `This run's summary was written by ${summary.model} (${summary.provider}).`
        : "This run's summary was built from the counts; no AI text was used.";
  }

  document.querySelector("#sources-table").replaceChildren(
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

fetch(DATA_URL)
  .then((response) => {
    if (!response.ok) throw new Error(`${DATA_URL} ${response.status}`);
    return response.json();
  })
  .then(render)
  .catch(() => {
    document.querySelector("#as-of").textContent = "";
    document.querySelector("#workspace").replaceChildren(document.querySelector("#error-template").content.cloneNode(true));
  });
