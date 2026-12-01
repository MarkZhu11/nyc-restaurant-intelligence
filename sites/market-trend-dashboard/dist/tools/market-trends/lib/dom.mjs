// Tiny DOM helpers shared by the Market Trends page and its method page.
import { safeLink } from "./board.mjs";

export function el(tag, className, text) {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (text != null) node.textContent = text;
  return node;
}

export function link(url, text, className) {
  const href = safeLink(url);
  if (!href) return el("span", className, text);
  const anchor = el("a", className, text);
  anchor.href = href;
  anchor.target = "_blank";
  anchor.rel = "noopener noreferrer";
  return anchor;
}

// Text that must not be machine-translated (names, headlines, AI text in one language).
export function raw(tag, className, text) {
  const node = el(tag, className, text);
  node.setAttribute("data-no-i18n", "");
  return node;
}

// The AI summary arrives in English and Chinese; CSS shows the one matching <html lang>.
export function bilingual(tag, className, en, zh) {
  const wrap = el(tag, className);
  wrap.append(raw("span", "lang-en", en));
  wrap.append(raw("span", "lang-zh", zh || en));
  return wrap;
}

export function table(headers, rows, className) {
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
