import { restaurantPoint } from "./lib/geo.mjs";

// Coordinates for restaurants whose API rows do not include them. Uses the
// Edge Function's `locations` action; until that action is deployed, a single
// restaurant falls back to the `profile` action (which already returns its
// point) and lists come back without pins.
export function createLocationLookup({ functionUrl, requestJson }) {
  const cache = new Map();
  let locationsAction = "unknown"; // "unknown" | "available" | "missing"

  async function fetchBatch(camisList, signal) {
    const url = new URL(functionUrl);
    url.searchParams.set("action", "locations");
    url.searchParams.set("camis", camisList.join(","));
    const body = await requestJson(url, { signal });
    locationsAction = "available";
    for (const row of body.locations ?? []) cache.set(String(row.camis), restaurantPoint(row));
    for (const camis of camisList) if (!cache.has(camis)) cache.set(camis, null);
  }

  async function profileFallback(camis, signal) {
    const url = new URL(functionUrl);
    url.searchParams.set("action", "profile");
    url.searchParams.set("camis", camis);
    const body = await requestJson(url, { signal });
    cache.set(camis, restaurantPoint(body.restaurant));
  }

  /** Map of CAMIS → [lat, lon] or null. Never throws; missing stays missing. */
  async function lookup(camisValues, { signal } = {}) {
    const wanted = [...new Set(camisValues.map(String).filter((value) => /^\d{8}$/.test(value)))];
    const missing = wanted.filter((camis) => !cache.has(camis));
    if (missing.length && functionUrl) {
      try {
        if (locationsAction !== "missing") {
          for (let index = 0; index < missing.length; index += 200) {
            await fetchBatch(missing.slice(index, index + 200), signal);
          }
        }
      } catch (error) {
        if (error.name === "AbortError") throw error;
        if (/unknown action/i.test(error.message ?? "")) locationsAction = "missing";
      }
      const stillMissing = missing.filter((camis) => !cache.has(camis));
      if (stillMissing.length === 1) {
        try {
          await profileFallback(stillMissing[0], signal);
        } catch (error) {
          if (error.name === "AbortError") throw error;
        }
      }
    }
    return new Map(wanted.map((camis) => [camis, cache.get(camis) ?? null]));
  }

  return {
    lookup,
    remember(record) {
      const point = restaurantPoint(record);
      if (record?.camis && point) cache.set(String(record.camis), point);
    },
    get listPinsAvailable() {
      return locationsAction !== "missing";
    },
  };
}
