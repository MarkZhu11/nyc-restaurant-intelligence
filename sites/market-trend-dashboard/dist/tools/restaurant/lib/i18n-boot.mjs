// Loaded by every page: <script type="module" src="…/lib/i18n-boot.mjs"></script>
// and a <span data-lang-switch></span> in the app bar where the language menu goes.
import {
  STORAGE_KEY,
  createLocalizer,
  createTranslator,
  pickLanguage,
  renderSwitcher,
} from "./i18n.mjs";
import { MESSAGES, PATTERNS } from "../i18n/messages.mjs";

function readStored() {
  try {
    return window.localStorage.getItem(STORAGE_KEY);
  } catch {
    return null;
  }
}

function store(lang) {
  try {
    window.localStorage.setItem(STORAGE_KEY, lang);
  } catch {
    // private mode: the choice lasts for this page only
  }
}

const localizer = createLocalizer(document, createTranslator(MESSAGES, PATTERNS));
const initial = pickLanguage({
  search: window.location.search,
  stored: readStored(),
  preferred: navigator.languages ?? [navigator.language],
});
localizer.apply(initial);
localizer.observe();

const selects = [];
function choose(lang) {
  store(lang);
  const applied = localizer.apply(lang);
  for (const select of selects) select.value = applied;
  const url = new URL(window.location.href);
  if (url.searchParams.has("lang")) {
    url.searchParams.set("lang", applied);
    window.history.replaceState(window.history.state, "", url);
  }
  document.dispatchEvent(new CustomEvent("ri:language", { detail: { lang: applied } }));
}
for (const container of document.querySelectorAll("[data-lang-switch]")) {
  selects.push(renderSwitcher(container, localizer.language, choose));
}
document.documentElement.dataset.i18nReady = "true";
