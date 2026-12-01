// Pure geography and colour helpers shared by every map and chart.
// No DOM access here, so node --test can cover it.

// DOHMH geocodes missing locations as 0/0; anything outside the city's
// bounding box is treated as "no coordinates" rather than drawn in the ocean.
export const NYC_BOUNDS = Object.freeze({ south: 40.45, north: 40.95, west: -74.3, east: -73.65 });
export const MANHATTAN_VIEW = Object.freeze({ center: [40.7831, -73.9712], zoom: 12 });
export const CITY_VIEW = Object.freeze({ center: [40.7057, -73.9264], zoom: 10 });

export const BOROUGH_BY_PREFIX = Object.freeze({
  MN: "Manhattan",
  BK: "Brooklyn",
  BX: "Bronx",
  QN: "Queens",
  SI: "Staten Island",
});

export function boroughForNta(code) {
  return BOROUGH_BY_PREFIX[String(code ?? "").slice(0, 2).toUpperCase()] ?? null;
}

export function restaurantPoint(record) {
  if (!record) return null;
  const lat = Number(record.latitude);
  const lon = Number(record.longitude);
  if (record.latitude === null || record.latitude === undefined || record.latitude === "") return null;
  if (record.longitude === null || record.longitude === undefined || record.longitude === "") return null;
  if (!Number.isFinite(lat) || !Number.isFinite(lon)) return null;
  if (lat < NYC_BOUNDS.south || lat > NYC_BOUNDS.north) return null;
  if (lon < NYC_BOUNDS.west || lon > NYC_BOUNDS.east) return null;
  return [lat, lon];
}

/** Great-circle distance in metres. */
export function distanceMeters([lat1, lon1], [lat2, lon2]) {
  const radians = Math.PI / 180;
  const dLat = (lat2 - lat1) * radians;
  const dLon = (lon2 - lon1) * radians;
  const a = Math.sin(dLat / 2) ** 2
    + Math.cos(lat1 * radians) * Math.cos(lat2 * radians) * Math.sin(dLon / 2) ** 2;
  return 2 * 6_371_000 * Math.asin(Math.min(1, Math.sqrt(a)));
}

export function formatDistance(meters) {
  if (!Number.isFinite(meters)) return "—";
  if (meters < 1000) return `${Math.round(meters / 10) * 10} m`;
  const km = meters / 1000;
  const miles = meters / 1609.344;
  return `${km.toFixed(km < 10 ? 1 : 0)} km (${miles.toFixed(1)} mi)`;
}

// Sequential ramps: one hue, light to dark, lightness strictly decreasing.
// Green follows the accent (more is the "good"/opportunity direction);
// rust is used where more means more inspection risk.
export const RAMPS = Object.freeze({
  green: ["#e8ebfb", "#c3cbf5", "#8e9ce6", "#5d6fd6", "#4253c9"],
  rust: ["#f9e6d6", "#f0c3a0", "#e0915f", "#bf5f2a", "#86340f"],
});
export const NO_DATA_FILL = "#eef1f7";

function finiteValues(values) {
  return values.map(Number).filter((value) => Number.isFinite(value)).sort((a, b) => a - b);
}

/**
 * Quantile class breaks: returns up to classes-1 ascending thresholds.
 * Duplicate thresholds collapse so a skewed distribution cannot create empty classes.
 */
export function quantileBreaks(values, classes = 5) {
  const sorted = finiteValues(values);
  if (sorted.length === 0 || classes < 2) return [];
  const breaks = [];
  for (let index = 1; index < classes; index += 1) {
    const position = (sorted.length - 1) * (index / classes);
    const lower = Math.floor(position);
    const upper = Math.ceil(position);
    const value = sorted[lower] + (sorted[upper] - sorted[lower]) * (position - lower);
    if (breaks.length === 0 || value > breaks.at(-1)) breaks.push(value);
  }
  // A threshold equal to the minimum would leave class 0 empty.
  return breaks.filter((value) => value > sorted[0]);
}

/** Index of the class a value falls into, 0 … breaks.length; null for missing. */
export function classIndex(value, breaks) {
  if (value === null || value === undefined || value === "") return null;
  const numeric = Number(value);
  if (!Number.isFinite(numeric)) return null;
  let index = 0;
  while (index < breaks.length && numeric >= breaks[index]) index += 1;
  return index;
}

/** Pick evenly spaced ramp steps so 3 classes use light/mid/dark, not the first three. */
export function rampForClasses(ramp, classes) {
  if (classes <= 1) return [ramp.at(-2) ?? ramp[0]];
  if (classes >= ramp.length) return [...ramp];
  return Array.from({ length: classes }, (_, index) =>
    ramp[Math.round((index * (ramp.length - 1)) / (classes - 1))],
  );
}

/**
 * Build a choropleth scale from NTA rows.
 * Returns { colorFor(value), legend: [{ color, label }], breaks }.
 */
export function buildChoroplethScale(values, { ramp = RAMPS.green, classes = 5, format = String } = {}) {
  const breaks = quantileBreaks(values, classes);
  const colors = rampForClasses(ramp, breaks.length + 1);
  const sorted = finiteValues(values);
  const legend = colors.map((color, index) => {
    const low = index === 0 ? sorted[0] : breaks[index - 1];
    const high = index === breaks.length ? sorted.at(-1) : breaks[index];
    return { color, label: sorted.length ? `${format(low)}–${format(high)}` : "—" };
  });
  return {
    breaks,
    legend,
    colorFor(value) {
      const index = classIndex(value, breaks);
      return index === null ? NO_DATA_FILL : colors[index];
    },
  };
}

// Pin colours reuse the status tokens of the design system (styles.css :root).
export const TONE_COLORS = Object.freeze({
  positive: "#1f7a52",
  watch: "#8a5d0e",
  warning: "#b4541a",
  negative: "#b93a34",
  neutral: "#5b6679",
});
export const SERIES_COLORS = Object.freeze(["#4253c9", "#e07a2e", "#1f8a8a", "#8a4d79"]);

// ---------------------------------------------------------------------------
// Static SVG locator (used by the printable report, where map tiles do not
// print reliably). Equirectangular projection corrected for latitude.

function eachPosition(geometry, callback) {
  if (!geometry) return;
  const polygons = geometry.type === "MultiPolygon" ? geometry.coordinates : [geometry.coordinates];
  for (const polygon of polygons) {
    for (const ring of polygon) {
      for (const position of ring) callback(position);
    }
  }
}

export function featureBounds(features) {
  const bounds = { west: Infinity, east: -Infinity, south: Infinity, north: -Infinity };
  for (const feature of features) {
    eachPosition(feature.geometry, ([lon, lat]) => {
      if (lon < bounds.west) bounds.west = lon;
      if (lon > bounds.east) bounds.east = lon;
      if (lat < bounds.south) bounds.south = lat;
      if (lat > bounds.north) bounds.north = lat;
    });
  }
  return Number.isFinite(bounds.west) ? bounds : null;
}

export function padBounds(bounds, ratio = 0.08) {
  const dx = (bounds.east - bounds.west) * ratio || 0.005;
  const dy = (bounds.north - bounds.south) * ratio || 0.005;
  return { west: bounds.west - dx, east: bounds.east + dx, south: bounds.south - dy, north: bounds.north + dy };
}

export function extendBounds(bounds, points) {
  const next = { ...bounds };
  for (const [lat, lon] of points) {
    next.west = Math.min(next.west, lon);
    next.east = Math.max(next.east, lon);
    next.south = Math.min(next.south, lat);
    next.north = Math.max(next.north, lat);
  }
  return next;
}

/** Grow bounds (never shrink) so height/width equals `ratio` after latitude correction. */
export function fitAspect(bounds, ratio) {
  const midLat = ((bounds.north + bounds.south) / 2) * (Math.PI / 180);
  const xScale = Math.cos(midLat);
  const spanX = (bounds.east - bounds.west) * xScale;
  const spanY = bounds.north - bounds.south;
  if (spanY / spanX > ratio) {
    const extra = (spanY / ratio - spanX) / xScale / 2;
    return { ...bounds, west: bounds.west - extra, east: bounds.east + extra };
  }
  const extra = (spanX * ratio - spanY) / 2;
  return { ...bounds, south: bounds.south - extra, north: bounds.north + extra };
}

/** Fit bounds into width×height; returns { project([lat, lon]) → [x, y], width, height }. */
export function makeProjector(bounds, width) {
  const midLat = ((bounds.north + bounds.south) / 2) * (Math.PI / 180);
  const xScale = Math.cos(midLat);
  const spanX = (bounds.east - bounds.west) * xScale;
  const spanY = bounds.north - bounds.south;
  const scale = width / spanX;
  const height = Math.max(1, Math.round(spanY * scale));
  return {
    width,
    height,
    project([lat, lon]) {
      return [
        Math.round(((lon - bounds.west) * xScale * scale) * 10) / 10,
        Math.round(((bounds.north - lat) * scale) * 10) / 10,
      ];
    },
  };
}

export function geometryPath(geometry, projector) {
  const parts = [];
  const polygons = geometry.type === "MultiPolygon" ? geometry.coordinates : [geometry.coordinates];
  for (const polygon of polygons) {
    for (const ring of polygon) {
      const points = ring.map(([lon, lat]) => projector.project([lat, lon]));
      if (points.length < 3) continue;
      parts.push(`M${points.map(([x, y]) => `${x},${y}`).join("L")}Z`);
    }
  }
  return parts.join("");
}

/** Features to draw around a focus: every NTA in the boroughs touched by the focus. */
export function locatorFeatures(features, focusCodes) {
  const boroughs = new Set(focusCodes.map(boroughForNta).filter(Boolean));
  if (boroughs.size === 0) return features.filter((feature) => feature.properties.borough === "Manhattan");
  return features.filter((feature) => boroughs.has(feature.properties.borough));
}
