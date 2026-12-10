// Borough route badges: one round, subway-style bullet per borough.
// Letters follow the borough (X = the Bronx, from its short form Bx, since B is Brooklyn);
// each colour is picked so no badge matches the MTA train that uses the same letter,
// so "Q" reads as Queens rather than the Q train. Styles live in lib/theme.css.

export const BOROUGH_BADGES = Object.freeze({
  Manhattan: "M",
  Brooklyn: "B",
  Queens: "Q",
  Bronx: "X",
  "Staten Island": "S",
});

const ALIASES = Object.freeze({
  "the bronx": "Bronx",
  "new york": "Manhattan",
  "kings": "Brooklyn",
  "richmond": "Staten Island",
  "mn": "Manhattan",
  "bk": "Brooklyn",
  "qn": "Queens",
  "bx": "Bronx",
  "si": "Staten Island",
});

/** Canonical borough name for a label or NTA prefix, or null when it is not one of the five. */
export function boroughName(value) {
  const text = String(value ?? "").trim();
  if (!text) return null;
  const exact = Object.keys(BOROUGH_BADGES).find((name) => name.toLowerCase() === text.toLowerCase());
  return exact ?? ALIASES[text.toLowerCase()] ?? null;
}

export function boroughLetter(value) {
  const name = boroughName(value);
  return name ? BOROUGH_BADGES[name] : null;
}

/**
 * A badge element for a borough, or null. It is decorative next to a written
 * borough name (default); pass { label: true } where the badge stands alone.
 */
export function boroughBadge(value, { label = false, size = "", doc = globalThis.document } = {}) {
  const name = boroughName(value);
  if (!name || !doc) return null;
  const badge = doc.createElement("span");
  badge.className = size ? `borough-badge is-${size}` : "borough-badge";
  badge.dataset.borough = BOROUGH_BADGES[name];
  badge.textContent = BOROUGH_BADGES[name];
  badge.title = name;
  if (label) {
    badge.setAttribute("role", "img");
    badge.setAttribute("aria-label", name);
  } else {
    badge.setAttribute("aria-hidden", "true");
  }
  return badge;
}
