import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { test } from "node:test";

// R6: one palette across pages, and text colours readable (WCAG AA, 4.5:1).
function tokens(path) {
  const css = readFileSync(new URL(path, import.meta.url), "utf8");
  const root = css.slice(css.indexOf(":root {"), css.indexOf("}", css.indexOf(":root {")));
  return Object.fromEntries([...root.matchAll(/--([\w-]+):\s*(#[0-9a-fA-F]{6})/g)].map((m) => [m[1], m[2].toLowerCase()]));
}

function luminance(hex) {
  const [r, g, b] = [1, 3, 5].map((i) => parseInt(hex.slice(i, i + 2), 16) / 255).map((c) => (c <= 0.03928 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4));
  return 0.2126 * r + 0.7152 * g + 0.0722 * b;
}

function contrast(a, b) {
  const [hi, lo] = [luminance(a), luminance(b)].sort((x, y) => y - x);
  return (hi + 0.05) / (lo + 0.05);
}

const web = tokens("../styles.css");
const trend = tokens("../../sites/market-trend-dashboard/trend/styles.css");
const portal = tokens("../../sites/market-trend-dashboard/portal/portal.css");

test("every page uses the same core colours", () => {
  for (const key of ["bg", "surface", "ink", "muted", "line", "appbar", "accent"]) {
    assert.equal(trend[key], web[key], `trend --${key}`);
    assert.equal(portal[key], web[key], `portal --${key}`);
  }
});

test("text colours meet 4.5:1 on their backgrounds", () => {
  const pairs = [
    ["ink", "bg"], ["ink-2", "bg"], ["muted", "bg"], ["muted", "surface"], ["accent", "surface"], ["accent-ink", "accent-soft"],
    ["positive", "positive-soft"], ["watch", "watch-soft"], ["negative", "negative-soft"],
  ];
  for (const [fg, bg] of pairs) {
    const ratio = contrast(web[fg], web[bg]);
    assert.ok(ratio >= 4.5, `--${fg} on --${bg} is ${ratio.toFixed(2)}:1`);
  }
  assert.ok(contrast("#ffffff", web.appbar) >= 4.5, "white on the app bar");
});
