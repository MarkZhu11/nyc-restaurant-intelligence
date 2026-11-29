// Finds the text fragments the runtime localizer will look up in a page's static HTML.
// Regex-based (no DOM in node); good enough for the hand-written pages in this repo.
import { normalize } from "./i18n.mjs";

const SKIP_BLOCKS = /<(script|style|code|pre|textarea|noscript|svg)\b[\s\S]*?<\/\1>/gi;
const NO_I18N = /<([a-z0-9-]+)\b[^>]*\bdata-no-i18n\b[^>]*>[\s\S]*?<\/\1>/gi;
const ATTRS = /\b(?:placeholder|title|aria-label|alt)="([^"]+)"/g;

function decode(text) {
  return text
    .replace(/&amp;/g, "&")
    .replace(/&lt;/g, "<")
    .replace(/&gt;/g, ">")
    .replace(/&quot;/g, '"')
    .replace(/&#39;/g, "'");
}

export function extractFragments(html) {
  const body = html.replace(/<head>[\s\S]*?<\/head>/i, (head) => {
    const title = /<title>([\s\S]*?)<\/title>/i.exec(head);
    return title ? `<title>${title[1]}</title>` : "";
  });
  const cleaned = body.replace(SKIP_BLOCKS, " ").replace(NO_I18N, " ");
  const out = new Set();
  for (const match of cleaned.matchAll(ATTRS)) out.add(normalize(decode(match[1])));
  for (const piece of cleaned.replace(/<[^>]+>/g, "\u0000").split("\u0000")) {
    const text = normalize(decode(piece));
    if (text && /[A-Za-z一-鿿]/.test(text)) out.add(text);
  }
  return [...out];
}
