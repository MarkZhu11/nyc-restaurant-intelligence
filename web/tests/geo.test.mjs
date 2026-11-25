import test from "node:test";
import assert from "node:assert/strict";

import {
  boroughForNta,
  buildChoroplethScale,
  classIndex,
  distanceMeters,
  fitAspect,
  formatDistance,
  geometryPath,
  locatorFeatures,
  makeProjector,
  quantileBreaks,
  rampForClasses,
  RAMPS,
  restaurantPoint,
  NO_DATA_FILL,
} from "../lib/geo.mjs";
import { barPercent, bestIndexes, niceMax, stackSegments, timeScale } from "../lib/charts.mjs";

test("restaurant points reject DOHMH 0/0 placeholders and out-of-city values", () => {
  assert.deepEqual(restaurantPoint({ latitude: 40.7306, longitude: -73.9866 }), [40.7306, -73.9866]);
  assert.deepEqual(restaurantPoint({ latitude: "40.7", longitude: "-73.9" }), [40.7, -73.9]);
  assert.equal(restaurantPoint({ latitude: 0, longitude: 0 }), null);
  assert.equal(restaurantPoint({ latitude: null, longitude: -73.9 }), null);
  assert.equal(restaurantPoint({ latitude: 42.6, longitude: -73.7 }), null);
  assert.equal(restaurantPoint({}), null);
  assert.equal(restaurantPoint(null), null);
});

test("distance and its label use metres below 1 km and km + miles above", () => {
  const meters = distanceMeters([40.7306, -73.9866], [40.7577, -73.9857]);
  assert.ok(meters > 2950 && meters < 3070, `got ${meters}`);
  assert.equal(formatDistance(437), "440 m");
  assert.equal(formatDistance(3010), "3.0 km (1.9 mi)");
  assert.equal(formatDistance(Number.NaN), "—");
});

test("borough comes from the NTA code prefix", () => {
  assert.equal(boroughForNta("MN0303"), "Manhattan");
  assert.equal(boroughForNta("bk0101"), "Brooklyn");
  assert.equal(boroughForNta("XX0101"), null);
  assert.equal(boroughForNta(null), null);
});

test("quantile breaks collapse duplicates and never leave the first class empty", () => {
  const round = (values) => values.map((value) => Math.round(value * 1000) / 1000);
  assert.deepEqual(round(quantileBreaks([1, 2, 3, 4, 5], 5)), [1.8, 2.6, 3.4, 4.2]);
  assert.deepEqual(round(quantileBreaks([0, 0, 0, 0, 1], 5)), [0.2]);
  assert.deepEqual(quantileBreaks([], 5), []);
  assert.deepEqual(quantileBreaks([2, 2, 2], 4), []);
});

test("class index keeps missing values missing", () => {
  const breaks = [0.1, 0.2];
  assert.equal(classIndex(0.05, breaks), 0);
  assert.equal(classIndex(0.1, breaks), 1);
  assert.equal(classIndex(0.5, breaks), 2);
  assert.equal(classIndex(null, breaks), null);
  assert.equal(classIndex("", breaks), null);
  assert.equal(classIndex("abc", breaks), null);
});

test("choropleth scale spans the ramp and labels every class", () => {
  const scale = buildChoroplethScale([0.01, 0.02, 0.05, 0.1, 0.2, 0.3], {
    classes: 3,
    format: (value) => value.toFixed(2),
  });
  assert.equal(scale.legend.length, 3);
  assert.equal(scale.legend[0].color, RAMPS.green[0]);
  assert.equal(scale.legend.at(-1).color, RAMPS.green.at(-1));
  assert.equal(scale.legend[0].label.startsWith("0.01"), true);
  assert.equal(scale.legend.at(-1).label.endsWith("0.30"), true);
  assert.equal(scale.colorFor(null), NO_DATA_FILL);
  assert.equal(scale.colorFor(0.3), RAMPS.green.at(-1));
  assert.deepEqual(rampForClasses(RAMPS.rust, 2), [RAMPS.rust[0], RAMPS.rust[4]]);
});

test("ramps get darker step by step", () => {
  const luminance = (hex) => {
    const [r, g, b] = [1, 3, 5].map((index) => parseInt(hex.slice(index, index + 2), 16));
    return 0.2126 * r + 0.7152 * g + 0.0722 * b;
  };
  for (const ramp of Object.values(RAMPS)) {
    for (let index = 1; index < ramp.length; index += 1) {
      assert.ok(luminance(ramp[index]) < luminance(ramp[index - 1]), `${ramp[index]} should be darker`);
    }
  }
});

const square = (code, borough, west, south, size = 0.01) => ({
  type: "Feature",
  properties: { nta_code: code, nta_name: code, borough },
  geometry: {
    type: "Polygon",
    coordinates: [[[west, south], [west + size, south], [west + size, south + size], [west, south + size], [west, south]]],
  },
});

test("static locator projection keeps north up and fills the requested aspect", () => {
  const bounds = fitAspect({ west: -74.0, east: -73.99, south: 40.7, north: 40.8 }, 0.62);
  const projector = makeProjector(bounds, 600);
  assert.equal(projector.height, 372);
  const [, northY] = projector.project([bounds.north, bounds.west]);
  const [, southY] = projector.project([bounds.south, bounds.west]);
  assert.ok(northY < southY);
  const path = geometryPath(square("MN0101", "Manhattan", -73.996, 40.75).geometry, projector);
  assert.match(path, /^M[\d.]+,[\d.]+(L[\d.]+,[\d.]+){4}Z$/);
});

test("locator draws the boroughs of its focus neighborhoods", () => {
  const features = [square("MN0101", "Manhattan", -74, 40.7), square("BK0101", "Brooklyn", -73.95, 40.7)];
  assert.deepEqual(locatorFeatures(features, ["BK0101"]).map((f) => f.properties.nta_code), ["BK0101"]);
  assert.deepEqual(locatorFeatures(features, []).map((f) => f.properties.nta_code), ["MN0101"]);
});

test("chart helpers clamp, pick the best value and stack segments", () => {
  assert.equal(barPercent(5, 10), 50);
  assert.equal(barPercent(20, 10), 100);
  assert.equal(barPercent(null, 10), 0);
  assert.equal(niceMax([12, 7]), 20);
  assert.equal(niceMax([]), 1);
  assert.deepEqual(bestIndexes([10, 21, 7], { lowerIsBetter: true }), [2]);
  assert.deepEqual(bestIndexes([0.8, 0.8]), []);
  assert.deepEqual(bestIndexes([0.5, null]), []);
  const stacked = stackSegments([{ label: "A", value: 3 }, { label: "B", value: 0 }, { label: "C", value: 1 }]);
  assert.equal(stacked.total, 4);
  assert.deepEqual(stacked.segments.map((segment) => segment.percent), [75, 25]);
  const x = timeScale(["2024-01-01", "2025-01-01"], [0, 100]);
  assert.equal(x("2024-01-01"), 0);
  assert.equal(x("2025-01-01"), 100);
  assert.equal(timeScale(["2024-01-01"], [0, 100])("2024-01-01"), 50);
});
