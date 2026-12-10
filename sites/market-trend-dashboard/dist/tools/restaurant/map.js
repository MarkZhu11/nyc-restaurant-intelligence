// Shared map layer for every tool: a Leaflet map on OpenStreetMap tiles (toned down in viz.css) with the
// 2020 NTA outlines always drawn on top, so the map still reads as New York
// when tiles are blocked or offline. Leaflet and the boundary file are bundled
// with the site (no third-party script), and both load on first use.
import {
  CITY_VIEW,
  MANHATTAN_VIEW,
  extendBounds,
  featureBounds,
  fitAspect,
  geometryPath,
  locatorFeatures,
  makeProjector,
  padBounds,
} from "./lib/geo.mjs";

const LEAFLET_JS = new URL("./vendor/leaflet/leaflet.js", import.meta.url);
const LEAFLET_CSS = new URL("./vendor/leaflet/leaflet.css", import.meta.url);
const NTA_GEOJSON = new URL("./data/nta2020.json", import.meta.url);

// CARTO basemaps started asking for an API key in autumn 2026 and draw an "API key required"
// watermark without one, so the site uses the standard OpenStreetMap tiles, which need no key
// (light use with attribution, per https://operations.osmfoundation.org/policies/tiles/).
export const TILE_URL = "https://tile.openstreetmap.org/{z}/{x}/{y}.png";
const TILE_ATTRIBUTION =
  '&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> contributors · NTA 2020: NYC DCP';

let leafletPromise = null;
let boundaryPromise = null;

function ensureStylesheet() {
  if (document.querySelector(`link[data-leaflet-css]`)) return;
  const link = document.createElement("link");
  link.rel = "stylesheet";
  link.href = LEAFLET_CSS.href;
  link.dataset.leafletCss = "";
  document.head.append(link);
}

export function loadLeaflet() {
  ensureStylesheet();
  if (window.L?.map) return Promise.resolve(window.L);
  if (!leafletPromise) {
    leafletPromise = new Promise((resolve, reject) => {
      const script = document.createElement("script");
      script.src = LEAFLET_JS.href;
      script.async = true;
      script.onload = () => (window.L?.map ? resolve(window.L) : reject(new Error("Map library failed to start.")));
      script.onerror = () => {
        leafletPromise = null;
        reject(new Error("Map library could not be loaded."));
      };
      document.head.append(script);
    });
  }
  return leafletPromise;
}

export function loadNtaBoundaries() {
  if (!boundaryPromise) {
    boundaryPromise = fetch(NTA_GEOJSON)
      .then((response) => {
        if (!response.ok) throw new Error(`Neighborhood boundaries failed to load (${response.status}).`);
        return response.json();
      })
      .catch((error) => {
        boundaryPromise = null;
        throw error;
      });
  }
  return boundaryPromise;
}

function el(tag, className, text) {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (text !== undefined && text !== null) node.textContent = String(text);
  return node;
}

function popupContent({ title, lines = [], action }) {
  const wrapper = el("div", "map-popup");
  if (title) wrapper.append(el("strong", "map-popup-title", title));
  for (const line of lines.filter(Boolean)) wrapper.append(el("span", "map-popup-line", line));
  if (action) {
    const button = el("button", "map-popup-action", action.label);
    button.type = "button";
    button.addEventListener("click", action.onClick);
    wrapper.append(button);
  }
  return wrapper;
}

const BASE_NTA_STYLE = {
  color: "#7d8781",
  weight: 0.6,
  opacity: 0.7,
  fillColor: "#ffffff",
  fillOpacity: 0,
};

/**
 * Create a map inside `container`. Returns a controller; every method is safe to
 * call before the map has finished loading (calls are queued).
 */
export function createMap(container, { view = MANHATTAN_VIEW, ariaLabel = "Map" } = {}) {
  container.classList.add("ri-map");
  container.setAttribute("role", "region");
  container.setAttribute("aria-label", ariaLabel);
  const canvas = el("div", "ri-map-canvas");
  const status = el("p", "ri-map-status", "Loading map…");
  container.replaceChildren(canvas, status);

  const state = {
    L: null,
    map: null,
    ntaLayer: null,
    pinLayer: null,
    choropleth: null,
    highlighted: new Set(),
    pins: new Map(),
  };

  function styleFor(feature) {
    const code = feature.properties.nta_code;
    const style = { ...BASE_NTA_STYLE };
    if (state.choropleth) {
      const value = state.choropleth.valueFor(code);
      style.fillColor = state.choropleth.colorFor(value);
      style.fillOpacity = value === null || value === undefined ? 0.35 : 0.72;
      // With a focus neighborhood, fade the fill so pins on top stay legible.
      if (state.highlighted.size) style.fillOpacity = state.highlighted.has(code) ? 0.2 : 0.4;
      style.color = "#ffffff";
      style.weight = 0.8;
      style.opacity = 1;
    }
    if (state.highlighted.has(code)) {
      style.color = "#141b2d";
      style.weight = 2.4;
      style.opacity = 1;
      if (!state.choropleth) {
        style.fillColor = "#4253c9";
        style.fillOpacity = 0.08;
      }
    }
    return style;
  }

  function restyle() {
    state.ntaLayer?.setStyle(styleFor);
    state.ntaLayer?.eachLayer((layer) => {
      if (state.highlighted.has(layer.feature.properties.nta_code)) layer.bringToFront();
    });
  }

  function bindNtaEvents(feature, layer) {
    layer.on({
      mouseover() {
        if (!state.choropleth) return;
        layer.setStyle({ weight: 2, color: "#141b2d" });
        layer.bringToFront();
      },
      mouseout() {
        if (!state.choropleth) return;
        layer.setStyle(styleFor(feature));
      },
      click() {
        state.choropleth?.onSelect?.(feature.properties.nta_code, feature.properties);
      },
    });
    layer.bindTooltip(() => {
      const props = feature.properties;
      const tooltip = el("div", "map-tooltip");
      tooltip.append(el("strong", "", props.nta_name), el("small", "", `${props.nta_code} · ${props.borough}`));
      const extra = state.choropleth?.tooltip?.(props.nta_code, props);
      if (extra) tooltip.append(el("span", "", extra));
      return tooltip;
    }, { sticky: true, direction: "top", offset: [0, -8], className: "ri-map-tooltip" });
  }

  const ready = Promise.all([loadLeaflet(), loadNtaBoundaries()])
    .then(([L, boundaries]) => {
      state.L = L;
      const map = L.map(canvas, {
        center: view.center,
        zoom: view.zoom,
        minZoom: 9,
        maxZoom: 18,
        scrollWheelZoom: false,
        zoomSnap: 0.5,
      });
      map.attributionControl.setPrefix(false);
      L.tileLayer(TILE_URL, {
        attribution: TILE_ATTRIBUTION,
        maxZoom: 19,
        detectRetina: false,
      }).addTo(map);
      state.ntaLayer = L.geoJSON(boundaries, { style: styleFor, onEachFeature: bindNtaEvents }).addTo(map);
      state.pinLayer = L.layerGroup().addTo(map);
      state.map = map;
      canvas.leafletMap = map; // exposed for tests and debugging
      state.boundaries = boundaries;
      status.remove();
      // Hidden tool views have zero size; recompute when the container appears or resizes.
      // A fit made while hidden is replayed once the map has a real size.
      if (typeof ResizeObserver === "function") {
        let hadSize = canvas.clientWidth > 0 && canvas.clientHeight > 0;
        new ResizeObserver(() => {
          const hasSize = canvas.clientWidth > 0 && canvas.clientHeight > 0;
          map.invalidateSize({ pan: false });
          if (hasSize && !hadSize) state.lastFit?.();
          hadSize = hasSize;
        }).observe(canvas);
      }
      // Wheel zoom only after the map has been clicked, so the page still scrolls.
      map.on("focus click", () => map.scrollWheelZoom.enable());
      map.on("blur mouseout", () => map.scrollWheelZoom.disable());
      return state;
    })
    .catch((error) => {
      status.textContent = error.message || "The map could not be loaded.";
      status.classList.add("is-error");
      throw error;
    });

  function whenReady(callback) {
    return ready.then(callback).catch(() => undefined);
  }

  function ntaBounds(codes) {
    const wanted = new Set(codes);
    const features = (state.boundaries?.features ?? []).filter((feature) => wanted.has(feature.properties.nta_code));
    return featureBounds(features);
  }

  function toLatLngBounds(bounds) {
    return state.L.latLngBounds([bounds.south, bounds.west], [bounds.north, bounds.east]);
  }

  function fitPins(located, { maxZoom, includeNtas }) {
    const points = located.map((pin) => pin.point);
    let bounds = includeNtas.length ? ntaBounds(includeNtas) : null;
    if (points.length) {
      bounds = bounds ? extendBounds(bounds, points) : extendBounds(
        { west: points[0][1], east: points[0][1], south: points[0][0], north: points[0][0] },
        points,
      );
    }
    if (!bounds) return;
    if (points.length === 1 && !includeNtas.length) {
      state.map.setView(points[0], maxZoom);
    } else {
      state.map.fitBounds(toLatLngBounds(padBounds(bounds, 0.04)), { padding: [28, 28], maxZoom });
    }
  }

  const controller = {
    ready,
    /** Colour every NTA by a value. Pass null to go back to plain outlines. */
    setChoropleth(options) {
      return whenReady(() => {
        state.choropleth = options;
        restyle();
      });
    },
    highlightNtas(codes = [], { fit = false, maxZoom = 15 } = {}) {
      return whenReady(() => {
        state.highlighted = new Set(codes.filter(Boolean));
        restyle();
        if (fit && state.highlighted.size) {
          const codes = [...state.highlighted];
          state.lastFit = () => {
            const bounds = ntaBounds(codes);
            if (bounds) state.map.fitBounds(toLatLngBounds(bounds), { padding: [24, 24], maxZoom });
          };
          state.lastFit();
        }
      });
    },
    /**
     * pins: [{ id, point: [lat, lon], color, label?, title, lines?, action? }]
     * A label (1–3 characters) draws a numbered pin; without one, a dot.
     */
    setPins(pins = [], { fit = true, maxZoom = 16, includeNtas = [] } = {}) {
      return whenReady(() => {
        const { L } = state;
        state.pinLayer.clearLayers();
        state.pins.clear();
        const located = pins.filter((pin) => pin.point);
        for (const pin of located) {
          let marker;
          if (pin.label !== undefined && pin.label !== null) {
            const icon = el("span", "map-pin", pin.label);
            icon.style.setProperty("--pin", pin.color);
            marker = L.marker(pin.point, {
              icon: L.divIcon({ html: icon, className: "map-pin-wrap", iconSize: [28, 28], iconAnchor: [14, 14] }),
              title: pin.title,
              alt: pin.title,
              riseOnHover: true,
              zIndexOffset: pin.z ?? 0,
              keyboard: true,
            });
          } else {
            marker = L.circleMarker(pin.point, {
              radius: pin.radius ?? 6,
              color: "#ffffff",
              weight: 2,
              fillColor: pin.color,
              fillOpacity: 0.95,
            });
          }
          marker.bindPopup(() => popupContent(pin), { closeButton: true, autoPanPadding: [24, 24] });
          if (pin.title) marker.bindTooltip(pin.title, { direction: "top", offset: [0, -12], className: "ri-map-tooltip" });
          marker.addTo(state.pinLayer);
          state.pins.set(String(pin.id), marker);
        }
        if (!fit) return;
        state.lastFit = () => fitPins(located, { maxZoom, includeNtas });
        state.lastFit();
      });
    },
    fitNtas(codes = [], { maxZoom = 15 } = {}) {
      return whenReady(() => {
        state.lastFit = () => {
          const bounds = ntaBounds(codes);
          if (bounds) state.map.fitBounds(toLatLngBounds(bounds), { padding: [16, 16], maxZoom });
        };
        state.lastFit();
      });
    },
    /** NTA codes in the boundary file, optionally for one borough. */
    ntaCodes(borough = null) {
      return (state.boundaries?.features ?? [])
        .filter((feature) => !borough || feature.properties.borough === borough)
        .map((feature) => feature.properties.nta_code);
    },
    openPin(id) {
      return whenReady(() => state.pins.get(String(id))?.openPopup());
    },
    setView(nextView = MANHATTAN_VIEW) {
      return whenReady(() => {
        state.lastFit = () => state.map.setView(nextView.center, nextView.zoom);
        state.lastFit();
      });
    },
    showCity() {
      return controller.setView(CITY_VIEW);
    },
    invalidate() {
      return whenReady(() => state.map.invalidateSize({ pan: false }));
    },
  };
  return controller;
}

/** A legend for a sequential choropleth or a set of categorical pins. */
export function buildLegend({ title, items, note, shape = "swatch" }) {
  const legend = el("div", "map-legend");
  if (title) legend.append(el("strong", "map-legend-title", title));
  const list = el("ul", `map-legend-items map-legend-shape-${shape}`);
  for (const item of items) {
    const entry = el("li");
    const swatch = el("span", "map-legend-swatch", item.symbol ?? "");
    swatch.style.setProperty("--swatch", item.color);
    entry.append(swatch, el("span", "", item.label));
    list.append(entry);
  }
  legend.append(list);
  if (note) legend.append(el("small", "map-legend-note", note));
  return legend;
}

const SVG_NS = "http://www.w3.org/2000/svg";
function svg(tag, attributes = {}) {
  const node = document.createElementNS(SVG_NS, tag);
  for (const [name, value] of Object.entries(attributes)) node.setAttribute(name, String(value));
  return node;
}

/**
 * Static, print-safe locator: the borough's NTA outlines, the focus NTAs
 * shaded, and numbered points. Returns an <svg> element.
 */
export function buildLocatorSvg({ boundaries, focusCodes = [], points = [], width = 640, zoomToFocus = true, label, city = false }) {
  const focus = new Set(focusCodes.filter(Boolean));
  const features = city ? boundaries.features : locatorFeatures(boundaries.features, [...focus]);
  const focusFeatures = features.filter((feature) => focus.has(feature.properties.nta_code));
  let bounds = featureBounds(zoomToFocus && focusFeatures.length ? focusFeatures : features);
  const located = points.filter((point) => point.point);
  if (located.length) bounds = extendBounds(bounds, located.map((point) => point.point));
  // Zoomed views keep some surrounding neighborhoods for orientation.
  bounds = fitAspect(padBounds(bounds, zoomToFocus && focusFeatures.length ? 0.45 : 0.04), 0.62);
  const projector = makeProjector(bounds, width);
  const { height } = projector;
  const root = svg("svg", {
    viewBox: `0 0 ${width} ${height}`,
    class: "locator-map",
    role: "img",
    "aria-label": label ?? "Location map",
  });
  const clip = svg("clipPath", { id: `locator-clip-${Math.random().toString(36).slice(2, 8)}` });
  clip.append(svg("rect", { x: 0, y: 0, width, height }));
  root.append(clip);
  const group = svg("g", { "clip-path": `url(#${clip.id})` });
  // Draw every NTA (the viewBox crops them) so neighbouring boroughs fill the frame.
  const inScope = new Set(features.map((feature) => feature.properties.nta_code));
  for (const feature of boundaries.features) {
    const code = feature.properties.nta_code;
    const className = focus.has(code) ? "locator-nta is-focus" : inScope.has(code) ? "locator-nta" : "locator-nta is-context";
    group.append(svg("path", { d: geometryPath(feature.geometry, projector), class: className }));
  }
  // One focus neighborhood gets a label; several would collide, so the caption names them.
  for (const feature of focusFeatures.length === 1 ? focusFeatures : []) {
    const [x, y] = labelPosition(feature, projector);
    const text = svg("text", { x, y, class: "locator-nta-label", "text-anchor": "middle" });
    text.textContent = feature.properties.nta_name;
    group.append(text);
  }
  for (const point of located) {
    const [x, y] = projector.project(point.point);
    const marker = svg("g", { class: "locator-point", transform: `translate(${x} ${y})` });
    marker.append(svg("circle", { r: 11, fill: point.color ?? "#4253c9" }));
    const text = svg("text", { "text-anchor": "middle", dy: "0.35em" });
    text.textContent = point.label ?? "";
    marker.append(text);
    group.append(marker);
  }
  root.append(group);
  return root;
}

function labelPosition(feature, projector) {
  const bounds = featureBounds([feature]);
  const [x1, y1] = projector.project([bounds.north, bounds.west]);
  const [x2, y2] = projector.project([bounds.south, bounds.east]);
  return [Math.round((x1 + x2) / 2), Math.round(y2 + 16)];
}
