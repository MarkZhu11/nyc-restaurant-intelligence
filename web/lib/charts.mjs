// Pure scale helpers for the SVG/HTML charts in charts.js.

export function isNumber(value) {
  return value !== null && value !== undefined && value !== "" && Number.isFinite(Number(value));
}

/** Bar length as a percentage of a domain maximum, clamped to 0–100. */
export function barPercent(value, max) {
  if (!isNumber(value) || !isNumber(max) || Number(max) <= 0) return 0;
  return Math.max(0, Math.min(100, (Number(value) / Number(max)) * 100));
}

/** A "nice" axis maximum at or above the largest value. */
export function niceMax(values, { floor = 0, step = null } = {}) {
  const numbers = values.filter(isNumber).map(Number);
  const top = Math.max(floor, ...numbers, 0);
  if (top === 0) return 1;
  const unit = step ?? 10 ** Math.floor(Math.log10(top));
  return Math.ceil(top / unit) * unit;
}

/** Index of the best value; ties return every tied index. lowerIsBetter flips it. */
export function bestIndexes(values, { lowerIsBetter = false } = {}) {
  const numbers = values.map((value) => (isNumber(value) ? Number(value) : null));
  const usable = numbers.filter((value) => value !== null);
  if (usable.length < 2) return [];
  const best = lowerIsBetter ? Math.min(...usable) : Math.max(...usable);
  if (usable.every((value) => value === best)) return [];
  return numbers.flatMap((value, index) => (value === best ? [index] : []));
}

const DAY = 86_400_000;

/** Linear time scale over ISO dates → [x0, x1]; one date centres in the range. */
export function timeScale(dates, [x0, x1]) {
  const times = dates.map((value) => Date.parse(`${value}T00:00:00Z`)).filter(Number.isFinite);
  if (times.length === 0) return () => (x0 + x1) / 2;
  let min = Math.min(...times);
  let max = Math.max(...times);
  if (max - min < DAY) {
    min -= 30 * DAY;
    max += 30 * DAY;
  }
  return (value) => {
    const time = Date.parse(`${value}T00:00:00Z`);
    if (!Number.isFinite(time)) return null;
    return x0 + ((time - min) / (max - min)) * (x1 - x0);
  };
}

/** Segment widths (percent) for a stacked bar; zero or missing counts drop out. */
export function stackSegments(segments) {
  const usable = segments.filter((segment) => isNumber(segment.value) && Number(segment.value) > 0);
  const total = usable.reduce((sum, segment) => sum + Number(segment.value), 0);
  if (total === 0) return { total: 0, segments: [] };
  return {
    total,
    segments: usable.map((segment) => ({
      ...segment,
      value: Number(segment.value),
      percent: (Number(segment.value) / total) * 100,
    })),
  };
}
