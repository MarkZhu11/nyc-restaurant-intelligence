/**
 * Pure helpers for the restaurant search and shareable links. Kept free of
 * DOM access so they can be unit tested with node --test.
 */

/** Split text into matched / unmatched runs for every occurrence of query. */
export function highlightSegments(text, query) {
  const source = String(text ?? "");
  const needle = String(query ?? "").trim().toLowerCase();
  if (!source || needle.length < 2) return [{ text: source, match: false }];

  const haystack = source.toLowerCase();
  const segments = [];
  let cursor = 0;
  let index = haystack.indexOf(needle);
  while (index !== -1) {
    if (index > cursor) segments.push({ text: source.slice(cursor, index), match: false });
    segments.push({ text: source.slice(index, index + needle.length), match: true });
    cursor = index + needle.length;
    index = haystack.indexOf(needle, cursor);
  }
  if (cursor < source.length) segments.push({ text: source.slice(cursor), match: false });
  return segments;
}

const RECENT_FIELDS = ["camis", "dba", "boro", "zipcode", "cuisine_description"];

/** Most-recent-first list of restaurants, de-duplicated by CAMIS. */
export function rememberRecent(list, restaurant, max = 6) {
  if (!restaurant?.camis) return Array.isArray(list) ? list.slice(0, max) : [];
  const entry = Object.fromEntries(
    RECENT_FIELDS.filter((field) => restaurant[field] !== undefined && restaurant[field] !== null)
      .map((field) => [field, String(restaurant[field])]),
  );
  const rest = (Array.isArray(list) ? list : []).filter(
    (item) => item && String(item.camis) !== String(restaurant.camis),
  );
  return [entry, ...rest].slice(0, max);
}

/** Validate a comma-separated CAMIS list from a URL: 8 digits each, unique, capped. */
export function parseCamisList(value, max = 4) {
  if (!value) return [];
  const seen = new Set();
  for (const raw of String(value).split(",")) {
    const camis = raw.trim();
    if (/^\d{8}$/.test(camis)) seen.add(camis);
    if (seen.size >= max) break;
  }
  return [...seen];
}

/** True when two CAMIS lists contain the same restaurants in the same order. */
export function sameSelection(left, right) {
  if (left.length !== right.length) return false;
  return left.every((camis, index) => String(camis) === String(right[index]));
}

/** Next active option index for listbox keyboard navigation. */
export function nextActiveIndex(current, count, key) {
  if (count <= 0) return -1;
  switch (key) {
    case "ArrowDown":
      return current < 0 || current >= count - 1 ? 0 : current + 1;
    case "ArrowUp":
      return current <= 0 ? count - 1 : current - 1;
    case "Home":
      return 0;
    case "End":
      return count - 1;
    default:
      return current;
  }
}
