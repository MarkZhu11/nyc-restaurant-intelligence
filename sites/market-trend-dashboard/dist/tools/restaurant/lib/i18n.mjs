// Runtime translation for the static pages (B1).
//
// Pages are authored in one language (tools in English, the portal partly in Chinese). Instead
// of rewriting every page around message keys, each visible text fragment is looked up in a
// dictionary keyed by its source text (whitespace collapsed). Text that JavaScript renders later
// is translated too, through a MutationObserver. Anything missing from the dictionary stays in
// its source language, so a partial dictionary never breaks a page.
//
// Mark a subtree with data-no-i18n to leave it alone (restaurant names, codes, user input).

// Every language the dictionary has a column for. Only English and Chinese cover the whole
// site (page text and the sentences the tools build), so only those two are offered for now.
// The other columns stay so they can be finished and switched back on later.
export const DICTIONARY_LANGUAGES = [
  { code: "en", label: "English" },
  { code: "zh", label: "中文" },
  { code: "es", label: "Español" },
  { code: "ja", label: "日本語" },
  { code: "ko", label: "한국어" },
  { code: "it", label: "Italiano" },
  { code: "bn", label: "বাংলা" },
];
const OFFERED = new Set(["en", "zh"]);
export const LANGUAGES = DICTIONARY_LANGUAGES.filter((l) => OFFERED.has(l.code));

export const DEFAULT_LANGUAGE = "en";
export const STORAGE_KEY = "ri-lang";
const CODES = new Set(LANGUAGES.map((l) => l.code));
const HTML_LANG = { en: "en", zh: "zh-CN", es: "es", ja: "ja", ko: "ko", it: "it", bn: "bn" };
const ATTRIBUTES = ["placeholder", "title", "aria-label", "alt", "data-label"];
const SKIP_TAGS = new Set(["SCRIPT", "STYLE", "CODE", "PRE", "TEXTAREA", "NOSCRIPT", "SVG"]);

export function normalize(text) {
  return String(text ?? "").replace(/\s+/g, " ").trim();
}

export function isSupported(code) {
  return CODES.has(code);
}

// ?lang= wins, then the saved choice, then the browser's preferred languages.
export function pickLanguage({ search = "", stored = null, preferred = [] } = {}) {
  const fromUrl = new URLSearchParams(search).get("lang");
  if (isSupported(fromUrl)) return fromUrl;
  if (isSupported(stored)) return stored;
  for (const tag of preferred) {
    const base = String(tag).toLowerCase().split("-")[0];
    if (isSupported(base)) return base;
  }
  return DEFAULT_LANGUAGE;
}

export function createTranslator(messages, patterns = []) {
  const table = new Map(Object.entries(messages).map(([source, row]) => [normalize(source), row]));
  return function translate(source, lang) {
    const key = normalize(source);
    if (!key) return null;
    const row = table.get(key);
    if (row?.[lang]) return row[lang];
    for (const pattern of patterns) {
      const match = pattern.re.exec(key);
      if (!match || !pattern[lang]) continue;
      // A pattern may decline (return null) when an embedded value is not one it knows.
      const translated = pattern[lang](...match.slice(1));
      if (translated != null) return translated;
    }
    return null;
  };
}

// Keep the original whitespace around a fragment so inline layout does not shift.
function withPadding(original, translated) {
  const lead = /^\s*/.exec(original)[0];
  const tail = /\s*$/.exec(original)[0];
  return `${lead}${translated}${tail}`;
}

export function createLocalizer(doc, translate) {
  const textSource = new WeakMap();
  const attrSource = new WeakMap();
  const written = new WeakMap(); // last value we wrote, to tell our edits from the page's
  let current = DEFAULT_LANGUAGE;
  let observer = null;

  function skipped(node) {
    for (let el = node.nodeType === 1 ? node : node.parentElement; el; el = el.parentElement) {
      if (SKIP_TAGS.has(el.tagName?.toUpperCase()) || el.hasAttribute?.("data-no-i18n")) return true;
    }
    return false;
  }

  function translateTextNode(node) {
    if (!textSource.has(node)) textSource.set(node, node.nodeValue);
    const source = textSource.get(node);
    const translated = translate(source, current);
    const next = translated == null ? source : withPadding(source, translated);
    if (node.nodeValue !== next) node.nodeValue = next;
    written.set(node, next);
  }

  function translateAttributes(el) {
    let sources = attrSource.get(el);
    for (const name of ATTRIBUTES) {
      if (!el.hasAttribute(name)) continue;
      if (!sources) attrSource.set(el, (sources = {}));
      if (!(name in sources)) sources[name] = el.getAttribute(name);
      const translated = translate(sources[name], current);
      const next = translated ?? sources[name];
      if (el.getAttribute(name) !== next) el.setAttribute(name, next);
    }
  }

  function attributeChanged(el, name) {
    const sources = attrSource.get(el) ?? {};
    const value = el.getAttribute(name);
    if (value == null) {
      delete sources[name];
      return;
    }
    const translatedBefore = sources[name] == null ? null : translate(sources[name], current);
    if (value === sources[name] || value === translatedBefore) return; // our own write
    sources[name] = value;
    attrSource.set(el, sources);
    translateAttributes(el);
  }

  function walk(root) {
    if (!root || skipped(root)) return;
    if (root.nodeType === 3) {
      translateTextNode(root);
      return;
    }
    if (root.nodeType !== 1 && root.nodeType !== 9) return;
    const start = root.nodeType === 9 ? root.documentElement : root;
    const stack = [start];
    while (stack.length) {
      const el = stack.pop();
      if (el.hasAttribute("data-no-i18n")) continue;
      // A text box keeps what the visitor typed, but its placeholder and label still translate.
      if (el.tagName?.toUpperCase() === "TEXTAREA") translateAttributes(el);
      if (SKIP_TAGS.has(el.tagName?.toUpperCase())) continue;
      translateAttributes(el);
      for (const child of el.childNodes) {
        if (child.nodeType === 3) translateTextNode(child);
        else if (child.nodeType === 1) stack.push(child);
      }
    }
  }

  function apply(lang) {
    current = isSupported(lang) ? lang : DEFAULT_LANGUAGE;
    doc.documentElement.lang = HTML_LANG[current];
    if (!textSource.has(doc)) textSource.set(doc, doc.title);
    doc.title = translate(textSource.get(doc), current) ?? textSource.get(doc);
    walk(doc);
    observer?.takeRecords(); // drop the records our own edits just queued
    return current;
  }

  function handle(records) {
    for (const record of records) {
      if (record.type === "characterData") {
        const node = record.target;
        if (node.nodeValue === written.get(node) || skipped(node)) continue;
        textSource.set(node, node.nodeValue); // the page replaced the text: new source
        translateTextNode(node);
      } else if (record.type === "attributes") {
        const target = record.target;
        const textBox = target.tagName?.toUpperCase() === "TEXTAREA" && !skipped(target.parentElement ?? target.ownerDocument.body);
        if (textBox || !skipped(target)) attributeChanged(target, record.attributeName);
      } else {
        for (const node of record.addedNodes) walk(node);
      }
    }
  }

  function observe() {
    const view = doc.defaultView;
    if (!view?.MutationObserver || observer) return observer;
    observer = new view.MutationObserver((records) => {
      handle(records);
      observer.takeRecords();
    });
    observer.observe(doc.body, {
      childList: true,
      subtree: true,
      characterData: true,
      attributes: true,
      attributeFilter: ATTRIBUTES,
    });
    return observer;
  }

  return { apply, observe, get language() { return current; } };
}

export function renderSwitcher(container, lang, onChange) {
  const doc = container.ownerDocument;
  const label = doc.createElement("label");
  label.className = "lang-switch";
  label.setAttribute("data-no-i18n", "");
  const hidden = doc.createElement("span");
  hidden.className = "lang-switch-label";
  hidden.textContent = "Language / 语言";
  const select = doc.createElement("select");
  select.setAttribute("aria-label", "Language / 语言");
  for (const { code, label: name } of LANGUAGES) {
    const option = doc.createElement("option");
    option.value = code;
    option.textContent = name;
    option.lang = HTML_LANG[code];
    select.append(option);
  }
  select.value = lang;
  select.addEventListener("change", () => onChange(select.value));
  label.append(hidden, select);
  container.replaceChildren(label);
  return select;
}
