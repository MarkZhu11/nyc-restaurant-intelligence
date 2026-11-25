import assert from "node:assert/strict";
import test from "node:test";

import {
  highlightSegments,
  nextActiveIndex,
  parseCamisList,
  rememberRecent,
  sameSelection,
} from "../lib/search-ui.mjs";

test("highlightSegments marks every case-insensitive match", () => {
  assert.deepEqual(highlightSegments("JOE & JOE'S", "joe"), [
    { text: "JOE", match: true },
    { text: " & ", match: false },
    { text: "JOE", match: true },
    { text: "'S", match: false },
  ]);
  assert.deepEqual(highlightSegments("Pizza", "x"), [{ text: "Pizza", match: false }]);
  assert.deepEqual(highlightSegments(null, "joe"), [{ text: "", match: false }]);
});

test("rememberRecent keeps newest first, unique by CAMIS, and capped", () => {
  let list = [];
  list = rememberRecent(list, { camis: "1", dba: "A", score: 10 });
  list = rememberRecent(list, { camis: "2", dba: "B" });
  list = rememberRecent(list, { camis: "1", dba: "A" });
  assert.deepEqual(list.map((item) => item.camis), ["1", "2"]);
  assert.equal("score" in list[0], false);
  for (let i = 3; i < 10; i += 1) list = rememberRecent(list, { camis: String(i) }, 3);
  assert.equal(list.length, 3);
  assert.deepEqual(rememberRecent("broken", null), []);
});

test("parseCamisList accepts only unique 8-digit ids up to the cap", () => {
  assert.deepEqual(parseCamisList("50043922, 50061281,abc,50043922"), ["50043922", "50061281"]);
  assert.deepEqual(parseCamisList("11111111,22222222,33333333", 2), ["11111111", "22222222"]);
  assert.deepEqual(parseCamisList(null), []);
});

test("sameSelection compares order and membership", () => {
  assert.equal(sameSelection(["1", "2"], ["1", "2"]), true);
  assert.equal(sameSelection(["1", "2"], ["2", "1"]), false);
  assert.equal(sameSelection(["1"], ["1", "2"]), false);
});

test("nextActiveIndex wraps around the list", () => {
  assert.equal(nextActiveIndex(-1, 3, "ArrowDown"), 0);
  assert.equal(nextActiveIndex(2, 3, "ArrowDown"), 0);
  assert.equal(nextActiveIndex(0, 3, "ArrowUp"), 2);
  assert.equal(nextActiveIndex(1, 3, "End"), 2);
  assert.equal(nextActiveIndex(1, 0, "ArrowDown"), -1);
});
