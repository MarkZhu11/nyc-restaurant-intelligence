import assert from "node:assert/strict";
import test from "node:test";

import { BOROUGH_BADGES, boroughBadge, boroughLetter, boroughName } from "../lib/borough.mjs";

test("every borough has its own letter", () => {
  assert.deepEqual(Object.values(BOROUGH_BADGES), ["M", "B", "Q", "X", "S"]);
  assert.equal(new Set(Object.values(BOROUGH_BADGES)).size, 5);
});

test("borough names, aliases and NTA prefixes map to one badge", () => {
  assert.equal(boroughLetter("Queens"), "Q");
  assert.equal(boroughLetter("the Bronx"), "X");
  assert.equal(boroughLetter("STATEN ISLAND"), "S");
  assert.equal(boroughLetter("BK"), "B");
  assert.equal(boroughName("New York"), "Manhattan");
  assert.equal(boroughLetter("Unknown"), null);
  assert.equal(boroughLetter(""), null);
});

test("badge is decorative unless it stands alone", () => {
  const made = [];
  const doc = {
    createElement(tag) {
      const attrs = {};
      const el = { tag, dataset: {}, attrs, setAttribute: (k, v) => { attrs[k] = v; } };
      made.push(el);
      return el;
    },
  };
  const quiet = boroughBadge("Brooklyn", { doc });
  assert.equal(quiet.textContent, "B");
  assert.equal(quiet.dataset.borough, "B");
  assert.equal(quiet.attrs["aria-hidden"], "true");
  const named = boroughBadge("Bronx", { doc, label: true, size: "lg" });
  assert.equal(named.className, "borough-badge is-lg");
  assert.equal(named.attrs["aria-label"], "Bronx");
  assert.equal(boroughBadge("Unknown", { doc }), null);
});
