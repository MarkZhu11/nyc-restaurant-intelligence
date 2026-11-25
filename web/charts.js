// Small, dependency-free chart builders. Each returns a DOM element styled by
// styles.css (.viz-*). Values are always printed next to the mark, so no chart
// relies on colour or hover alone.
import { barPercent, bestIndexes, isNumber, niceMax, stackSegments, timeScale } from "./lib/charts.mjs";
import { formatDate } from "./lib/metrics.mjs";

function el(tag, className, text) {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (text !== undefined && text !== null) node.textContent = String(text);
  return node;
}

const SVG_NS = "http://www.w3.org/2000/svg";
function svg(tag, attributes = {}) {
  const node = document.createElementNS(SVG_NS, tag);
  for (const [name, value] of Object.entries(attributes)) node.setAttribute(name, String(value));
  return node;
}

/**
 * Small multiples of horizontal bars, one panel per metric and one bar per
 * restaurant (series colour = column colour used everywhere else).
 * metrics: [{ label, note, format(value), values: [...], max?, lowerIsBetter? }]
 * names: restaurant names in series order.
 */
export function buildMetricSmallMultiples({ metrics, names }) {
  const wrapper = el("div", "viz-multiples-wrap");
  const legend = el("ul", "viz-series-legend");
  legend.setAttribute("aria-label", "Restaurants");
  names.forEach((name, index) => {
    const item = el("li", `series-${index + 1}`);
    item.append(el("span", "column-marker", index + 1), el("span", "", name));
    legend.append(item);
  });
  const grid = el("div", "viz-multiples");
  wrapper.append(legend, grid);
  for (const metric of metrics) {
    const panel = el("figure", "viz-panel");
    const caption = el("figcaption", "viz-panel-title");
    caption.append(el("strong", "", metric.label));
    if (metric.note) caption.append(el("small", "", metric.note));
    panel.append(caption);
    const max = metric.max ?? niceMax(metric.values);
    const best = new Set(metric.compare === false ? [] : bestIndexes(metric.values, { lowerIsBetter: metric.lowerIsBetter }));
    const list = el("ul", "viz-bars");
    metric.values.forEach((value, index) => {
      const row = el("li", `viz-bar-row series-${index + 1}`);
      row.title = `${names[index]}: ${metric.format(value)}`;
      const label = el("span", "viz-bar-label");
      label.append(el("span", "column-marker", index + 1));
      label.setAttribute("aria-label", names[index]);
      const track = el("span", "viz-bar-track");
      const fill = el("span", isNumber(value) ? "viz-bar-fill" : "viz-bar-fill is-missing");
      fill.style.width = `${isNumber(value) ? Math.max(1.5, barPercent(value, max)) : 0}%`;
      track.append(fill);
      const text = el("span", "viz-bar-value", metric.format(value));
      if (best.has(index)) {
        text.append(el("span", "viz-best", metric.lowerIsBetter ? " · lowest" : " · highest"));
      }
      row.append(label, track, text);
      list.append(row);
    });
    panel.append(list);
    grid.append(panel);
  }
  return wrapper;
}

/**
 * One stacked bar with a legend underneath.
 * segments: [{ label, value, className }] (className picks a token colour).
 */
export function buildStackedBar({ segments, label, format = (value) => String(value) }) {
  const { total, segments: stacked } = stackSegments(segments);
  const figure = el("figure", "viz-stack");
  const bar = el("div", "viz-stack-bar");
  bar.setAttribute("role", "img");
  bar.setAttribute(
    "aria-label",
    `${label ?? "Distribution"}: ${segments.map((segment) => `${segment.label} ${format(segment.value ?? 0)}`).join(", ")}`,
  );
  for (const segment of stacked) {
    const part = el("span", `viz-stack-segment ${segment.className ?? ""}`);
    part.style.width = `${segment.percent}%`;
    part.title = `${segment.label}: ${format(segment.value)} (${segment.percent.toFixed(0)}%)`;
    if (segment.percent >= 9) part.textContent = format(segment.value);
    bar.append(part);
  }
  if (total === 0) bar.append(el("span", "viz-stack-empty", "No rated restaurants"));
  const legend = el("ul", "viz-legend");
  for (const segment of segments) {
    const item = el("li");
    item.append(
      el("span", `viz-legend-swatch ${segment.className ?? ""}`),
      el("span", "", `${segment.label} ${format(segment.value ?? 0)}`),
    );
    legend.append(item);
  }
  figure.append(bar, legend);
  return figure;
}

/**
 * Inspection score history on a real time axis with A/B/C bands.
 * rows: [{ inspection_date, score, grade?, inspection_type? }] (any order).
 */
export function buildScoreHistory(rows, { width = 640, height = 220, label = "Inspection score history" } = {}) {
  const usable = rows
    .filter((row) => isNumber(row.score) && row.inspection_date)
    .map((row) => ({ ...row, score: Number(row.score) }))
    .sort((a, b) => String(a.inspection_date).localeCompare(String(b.inspection_date)));
  const figure = el("figure", "viz-history");
  if (usable.length === 0) {
    figure.append(el("p", "chart-empty", "No scored inspections are available."));
    return figure;
  }
  const pad = { top: 18, right: 34, bottom: 30, left: 34 };
  const max = Math.max(35, Math.ceil(Math.max(...usable.map((row) => row.score)) / 5) * 5 + 5);
  const y = (value) => pad.top + ((max - value) / max) * (height - pad.top - pad.bottom);
  const x = timeScale(usable.map((row) => row.inspection_date), [pad.left + 8, width - pad.right - 8]);
  const root = svg("svg", { viewBox: `0 0 ${width} ${height}`, class: "viz-history-chart", role: "img", "aria-label": label });

  [["A", 0, 13.5, "band-a"], ["B", 13.5, 27.5, "band-b"], ["C", 27.5, max, "band-c"]].forEach(([name, low, high, className]) => {
    const top = y(high);
    const bottom = y(low);
    root.append(svg("rect", { x: pad.left, y: top, width: width - pad.left - pad.right, height: bottom - top, class: `grade-band ${className}` }));
    const text = svg("text", { x: width - pad.right + 14, y: (top + bottom) / 2 + 4, "text-anchor": "middle", class: "band-label" });
    text.textContent = name;
    root.append(text);
  });
  [0, 13, 27].forEach((tick) => {
    const text = svg("text", { x: pad.left - 6, y: y(tick) + 4, "text-anchor": "end", class: "axis-label" });
    text.textContent = String(tick);
    root.append(text);
  });

  const points = usable.map((row) => ({ row, x: x(row.inspection_date), y: y(row.score) }));
  root.append(svg("polyline", { points: points.map((point) => `${point.x},${point.y}`).join(" "), class: "trend-line" }));
  points.forEach((point, index) => {
    const group = svg("g", { class: "trend-point" });
    const circle = svg("circle", { cx: point.x, cy: point.y, r: 5 });
    const title = svg("title");
    title.textContent = [`${formatDate(point.row.inspection_date)}: score ${point.row.score}`, point.row.grade ? `grade ${point.row.grade}` : null, point.row.inspection_type]
      .filter(Boolean)
      .join(" · ");
    circle.append(title);
    const value = svg("text", { x: point.x, y: point.y - 10, "text-anchor": "middle", class: "point-score" });
    value.textContent = String(point.row.score);
    group.append(circle, value);
    root.append(group);
    if (index === 0 || index === points.length - 1 || points.length <= 6) {
      const date = svg("text", {
        x: point.x,
        y: height - 8,
        "text-anchor": points.length === 1 ? "middle" : index === 0 ? "start" : index === points.length - 1 ? "end" : "middle",
        class: "axis-label",
      });
      date.textContent = formatDate(point.row.inspection_date);
      root.append(date);
    }
  });
  figure.append(root);
  return figure;
}

/**
 * Horizontal bars that diverge from zero (growth/momentum style values).
 * rows: [{ label, value, display, note }] — value in any unit; display is the printed text.
 */
export function buildDivergingBars(rows, { label = "Signal direction" } = {}) {
  const list = el("ul", "viz-diverging");
  list.setAttribute("aria-label", label);
  const max = Math.max(...rows.filter((row) => isNumber(row.value)).map((row) => Math.abs(Number(row.value))), 0.0001);
  for (const row of rows) {
    const item = el("li", "viz-diverging-row");
    item.append(el("span", "viz-diverging-label", row.label));
    const track = el("span", "viz-diverging-track");
    if (isNumber(row.value)) {
      const value = Number(row.value);
      const fill = el("span", `viz-diverging-fill ${value >= 0 ? "is-up" : "is-down"}`);
      fill.style.width = `${(Math.abs(value) / max) * 50}%`;
      track.append(fill);
    } else {
      track.append(el("span", "viz-diverging-unknown", "Not measured"));
    }
    item.append(track, el("span", "viz-diverging-value", row.display));
    if (row.note) item.title = row.note;
    list.append(item);
  }
  return list;
}
