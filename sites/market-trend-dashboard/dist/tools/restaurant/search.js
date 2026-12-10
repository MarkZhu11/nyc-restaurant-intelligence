/**
 * Restaurant search combobox shared by the comparison, risk and report tools.
 *
 * - Debounced search with request cancellation.
 * - Arrow keys / Home / End move through results; Enter picks the active
 *   result (or the first one); Escape closes, then clears.
 * - Matching text is highlighted so it is clear why a result appeared.
 * - When the box is empty, recently viewed restaurants (shared by all tools,
 *   kept in localStorage on this device only) are offered instead.
 */
import { highlightSegments, nextActiveIndex, rememberRecent } from "./lib/search-ui.mjs";

const RECENT_KEY = "ri.recentRestaurants.v1";

export function loadRecentRestaurants() {
  try {
    const parsed = JSON.parse(window.localStorage.getItem(RECENT_KEY) ?? "[]");
    return Array.isArray(parsed) ? parsed : [];
  } catch {
    return [];
  }
}

export function recordRecentRestaurant(restaurant) {
  try {
    window.localStorage.setItem(
      RECENT_KEY,
      JSON.stringify(rememberRecent(loadRecentRestaurants(), restaurant)),
    );
  } catch {
    // Storage can be unavailable (private mode, quota); recents are optional.
  }
}

function appendHighlighted(target, text, query) {
  highlightSegments(text, query).forEach((segment) => {
    if (segment.match) {
      const mark = document.createElement("mark");
      mark.textContent = segment.text;
      target.append(mark);
    } else {
      target.append(document.createTextNode(segment.text));
    }
  });
  return target;
}

export function attachRestaurantSearch({
  input,
  results,
  spinner,
  functionUrl,
  requestJson,
  createElement,
  isExcluded = () => false,
  onSelect,
  onMissingUrl = () => {},
}) {
  const shell = input.closest(".search-shell");
  let timer = null;
  let controller = null;
  let options = [];
  let active = -1;
  let suppressFocusOpen = false;

  function setActive(index) {
    options.forEach((option, optionIndex) => {
      const isActive = optionIndex === index;
      option.classList.toggle("is-active", isActive);
      option.setAttribute("aria-selected", String(isActive));
    });
    active = index;
    if (index >= 0 && options[index]) {
      input.setAttribute("aria-activedescendant", options[index].id);
      options[index].scrollIntoView({ block: "nearest" });
    } else {
      input.removeAttribute("aria-activedescendant");
    }
  }

  function close() {
    results.hidden = true;
    input.setAttribute("aria-expanded", "false");
    setActive(-1);
  }

  function open() {
    results.hidden = false;
    input.setAttribute("aria-expanded", "true");
  }

  function choose(restaurant) {
    recordRecentRestaurant(restaurant);
    input.value = "";
    close();
    suppressFocusOpen = true;
    onSelect(restaurant);
    window.setTimeout(() => {
      suppressFocusOpen = false;
    }, 0);
  }

  function optionFor(restaurant, query, index) {
    const button = createElement("button", "search-result");
    button.type = "button";
    button.id = `${results.id}-option-${index}`;
    button.tabIndex = -1;
    button.setAttribute("role", "option");
    button.setAttribute("aria-selected", "false");

    const primary = createElement("span", "result-primary");
    primary.append(
      appendHighlighted(createElement("strong"), restaurant.dba || "Unnamed restaurant", query),
      createElement("span", "result-grade", restaurant.boro || "NYC"),
    );
    const detail = [
      restaurant.cuisine_description,
      restaurant.zipcode,
      `CAMIS ${restaurant.camis}`,
    ].filter(Boolean).join(" · ");
    button.append(primary, appendHighlighted(createElement("span", "result-detail"), detail, query));
    button.addEventListener("mousemove", () => {
      if (active !== index) setActive(index);
    });
    button.addEventListener("click", () => choose(restaurant));
    return button;
  }

  function render(restaurants, { query = "", heading = null } = {}) {
    results.replaceChildren();
    options = [];
    setActive(-1);
    const available = restaurants.filter((restaurant) => !isExcluded(restaurant));

    if (available.length === 0) {
      if (!query) {
        close();
        return;
      }
      const empty = createElement("div", "search-empty");
      empty.append(
        createElement("strong", "", `No restaurant matches “${query}” in the current snapshot.`),
        createElement("span", "", "Try part of the name, an 8-digit CAMIS, or a 5-digit ZIP code."),
        createElement("span", "", "A restaurant that opened recently appears after its first inspection is published."),
      );
      results.append(empty);
    } else {
      if (heading) {
        const label = createElement("p", "search-heading", heading);
        label.setAttribute("role", "presentation");
        results.append(label);
      }
      options = available.map((restaurant, index) => optionFor(restaurant, query, index));
      results.append(...options);
      const hint = createElement("p", "search-keys", "↑ ↓ to move · Enter to add · Esc to close");
      hint.setAttribute("aria-hidden", "true");
      results.append(hint);
    }
    open();
  }

  function showRecent() {
    if (input.value.trim().length >= 2) return;
    render(loadRecentRestaurants(), { heading: "Recently viewed on this device" });
  }

  async function run() {
    const query = input.value.trim();
    if (query.length < 2) {
      showRecent();
      return;
    }
    if (!functionUrl) {
      onMissingUrl();
      return;
    }
    controller?.abort();
    controller = new AbortController();
    spinner.hidden = false;
    try {
      const url = new URL(functionUrl);
      url.searchParams.set("action", "search");
      url.searchParams.set("q", query);
      url.searchParams.set("limit", "12");
      const body = await requestJson(url, { signal: controller.signal });
      if (input.value.trim() !== query) return;
      render(body.restaurants ?? [], { query });
    } catch (error) {
      if (error.name !== "AbortError") {
        results.replaceChildren(createElement("p", "search-empty", error.message || "Search failed."));
        open();
      }
    } finally {
      spinner.hidden = true;
    }
  }

  input.addEventListener("input", () => {
    window.clearTimeout(timer);
    if (input.value.trim().length < 2) {
      controller?.abort();
      spinner.hidden = true;
      showRecent();
      return;
    }
    timer = window.setTimeout(run, 220);
  });

  input.addEventListener("focus", () => {
    if (!suppressFocusOpen && results.hidden) showRecent();
  });

  input.addEventListener("keydown", (event) => {
    if (event.key === "Escape") {
      if (!results.hidden) {
        event.preventDefault();
        close();
      } else if (input.value) {
        event.preventDefault();
        input.value = "";
      }
      return;
    }
    if (["ArrowDown", "ArrowUp"].includes(event.key) && results.hidden) {
      event.preventDefault();
      if (input.value.trim().length >= 2) run();
      else showRecent();
      return;
    }
    if (["ArrowDown", "ArrowUp", "Home", "End"].includes(event.key) && options.length > 0) {
      if ((event.key === "Home" || event.key === "End") && active < 0) return;
      event.preventDefault();
      setActive(nextActiveIndex(active, options.length, event.key));
      return;
    }
    if (event.key === "Enter" && !results.hidden && options.length > 0) {
      event.preventDefault();
      options[active >= 0 ? active : 0].click();
    }
  });

  document.addEventListener("click", (event) => {
    if (!shell.contains(event.target)) close();
  });

  return {
    close,
    focus: () => input.focus({ preventScroll: true }),
  };
}
