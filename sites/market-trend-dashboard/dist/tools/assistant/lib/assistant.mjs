// Pure helpers for the analytics assistant page: answer rendering, source tables and the
// Markdown report export. No DOM access, so web/tests/assistant.test.mjs can run them in Node.

export const EXAMPLES = [
  {
    label: "Riskiest neighborhoods in Brooklyn",
    question:
      "Which Brooklyn neighborhoods have the highest share of high or elevated risk restaurants?",
  },
  { label: "Explain one risk score", question: "Explain the risk score of Katz's Delicatessen." },
  {
    label: "Compare two neighborhoods",
    question:
      "Compare Upper West Side and Murray Hill for opening a new restaurant: opportunity rank, cuisine gaps and inspection risk.",
  },
  { label: "How grades work", question: "How are NYC restaurant letter grades and Grade Pending assigned?" },
  { label: "法拉盛的高风险餐厅", question: "法拉盛（Flushing）有哪些风险分数最高的餐厅？为什么？" },
];

export function functionUrl(config) {
  const base = String(config?.supabaseUrl ?? "").replace(/\/$/, "");
  if (!base) return "";
  return `${base}/functions/v1/${config?.functionName ?? "analytics-assistant"}`;
}

export function escapeHtml(value) {
  return String(value ?? "")
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;")
    .replaceAll("'", "&#39;");
}

function inline(text, knownIds) {
  return escapeHtml(text)
    .replace(/\*\*([^*]+)\*\*/g, "<strong>$1</strong>")
    .replace(/`([^`]+)`/g, "<code>$1</code>")
    .replace(/\[(Q|D)(\d+)\]/g, (match, kind, number) => {
      const id = `${kind}${number}`;
      if (!knownIds.has(id)) return "";
      return `<a class="cite cite-${kind === "Q" ? "data" : "doc"}" href="#src-${id}" data-source="${id}">${id}</a>`;
    });
}

// Small Markdown subset: paragraphs, "-"/"*"/"1." lists, **bold**, `code`, citations.
export function renderAnswerHtml(answer, sources = [], { idPrefix = "" } = {}) {
  const knownIds = new Set(sources.map((source) => source.id));
  const blocks = [];
  let list = null;
  const closeList = () => {
    if (list) blocks.push(`<${list.tag}>${list.items.join("")}</${list.tag}>`);
    list = null;
  };
  for (const raw of String(answer ?? "").split(/\r?\n/)) {
    const line = raw.trim();
    const bullet = line.match(/^[-*•]\s+(.*)$/);
    const numbered = line.match(/^\d+[.)]\s+(.*)$/);
    if (bullet || numbered) {
      const tag = bullet ? "ul" : "ol";
      if (!list || list.tag !== tag) {
        closeList();
        list = { tag, items: [] };
      }
      list.items.push(`<li>${inline((bullet ?? numbered)[1], knownIds)}</li>`);
      continue;
    }
    closeList();
    if (!line) continue;
    const heading = line.match(/^#{1,4}\s+(.*)$/);
    blocks.push(heading ? `<h4>${inline(heading[1], knownIds)}</h4>` : `<p>${inline(line, knownIds)}</p>`);
  }
  closeList();
  const html = blocks.join("");
  return idPrefix ? html.replaceAll('href="#src-', `href="#${idPrefix}src-`) : html;
}

// Doc excerpts are raw Markdown; show them as plain text (tables become "a · b" rows).
export function plainExcerpt(text) {
  return String(text ?? "")
    .replace(/\|\s*:?-{3,}:?\s*(\|\s*:?-{3,}:?\s*)*\|/g, " ")
    .replace(/\*\*([^*]+)\*\*/g, "$1")
    .replace(/`([^`]+)`/g, "$1")
    .replace(/\s*\|\s*\|\s*/g, " / ")
    .replace(/^\s*\|\s*|\s*\|\s*$/g, "")
    .replace(/\s*\|\s*/g, " · ")
    .replace(/\s+/g, " ")
    .trim();
}

export function sourceTitle(source) {
  if (source?.type === "doc") return plainExcerpt(`${source.title} › ${source.heading}`);
  if (source?.type === "query") return source.description;
  return "";
}

function formatCell(value) {
  if (value === null || value === undefined) return "—";
  if (typeof value === "number") {
    if (Number.isInteger(value)) return value.toLocaleString("en-US");
    return Math.abs(value) < 1 ? value.toFixed(3) : value.toFixed(1);
  }
  if (typeof value === "boolean") return value ? "yes" : "no";
  if (typeof value === "object") return JSON.stringify(value);
  return String(value);
}

// First rows and columns of a query source, formatted for a compact table.
export function rowsTable(rows, { maxRows = 8, maxColumns = 7 } = {}) {
  const list = Array.isArray(rows) ? rows : [];
  const columns = [];
  for (const row of list) {
    for (const key of Object.keys(row ?? {})) {
      if (!columns.includes(key)) columns.push(key);
    }
  }
  const shown = columns.slice(0, maxColumns);
  return {
    columns: shown,
    hiddenColumns: columns.length - shown.length,
    rows: list.slice(0, maxRows).map((row) => shown.map((column) => formatCell(row?.[column]))),
    hiddenRows: Math.max(0, list.length - maxRows),
  };
}

export function toMarkdownReport({ question, answer, sources = [], model, askedAt, dataVersion }) {
  const lines = [
    "# Restaurant Intelligence · analytics answer",
    "",
    `**Question:** ${question}`,
    "",
    String(answer ?? "").trim(),
    "",
    "## Sources",
    "",
  ];
  const cited = sources.filter((source) => source.cited);
  for (const source of cited.length ? cited : sources) {
    if (source.type === "doc") {
      lines.push(`- **[${source.id}]** ${source.title} › ${source.heading} (\`${source.path}\`)`);
    } else {
      lines.push(`- **[${source.id}]** Data query: ${source.description}, ${source.rowCount} rows`);
      const table = rowsTable(source.rows, { maxRows: 5, maxColumns: 6 });
      if (table.columns.length) {
        lines.push("", `  | ${table.columns.join(" | ")} |`, `  |${table.columns.map(() => " --- |").join("")}`);
        for (const row of table.rows) lines.push(`  | ${row.map((cell) => cell.replaceAll("|", "/")).join(" | ")} |`);
        lines.push("");
      }
    }
  }
  lines.push(
    "",
    "---",
    `Generated ${askedAt ?? new Date().toISOString()} by the Restaurant Intelligence analytics ` +
      `assistant (${model ?? "model"})${dataVersion ? `, data snapshot ${dataVersion}` : ""}. ` +
      "Answers are written by a language model from the sources above; check the sources before " +
      "relying on a number. The risk score is a triage ranking, not a food-safety rating.",
  );
  return lines.join("\n") + "\n";
}

export function pickLanguage(storage, navigatorLanguage) {
  let stored = null;
  try {
    stored = storage?.getItem?.("ri-lang") ?? null;
  } catch {
    stored = null;
  }
  const value = stored || String(navigatorLanguage ?? "").slice(0, 2).toLowerCase();
  return /^[a-z]{2}$/.test(value) ? value : null;
}
