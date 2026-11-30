// Pure helpers for the "What changed" page. No DOM access, so they run under node --test.

export const BOROUGHS = ["Bronx", "Brooklyn", "Manhattan", "Queens", "Staten Island"];

const MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];

// "2026-11-25" -> "Nov 25, 2026". Parsed by hand so the browser time zone cannot shift the day.
export function formatDate(iso) {
  if (!iso || !/^\d{4}-\d{2}-\d{2}/.test(iso)) return "—";
  const [year, month, day] = iso.slice(0, 10).split("-").map(Number);
  if (month < 1 || month > 12) return "—";
  return `${MONTHS[month - 1]} ${day}, ${year}`;
}

// "20261129T041553Z" -> "Nov 29, 2026"
export function snapshotDate(snapshotId) {
  const match = /^(\d{4})(\d{2})(\d{2})T/.exec(snapshotId ?? "");
  return match ? formatDate(`${match[1]}-${match[2]}-${match[3]}`) : "—";
}

export function formatCount(value) {
  return value == null ? "—" : Number(value).toLocaleString("en-US");
}

export function signed(value) {
  if (value == null) return "—";
  if (value === 0) return "0";
  return `${value > 0 ? "+" : "−"}${Math.abs(value).toLocaleString("en-US")}`;
}

export function headline(report) {
  const from = formatDate(report.previous.data_through);
  const to = formatDate(report.current.data_through);
  return `Inspections recorded from ${from} to ${to}`;
}

export function summaryStats(report) {
  const { inspections, grades, closures, restaurants } = report;
  return [
    {
      id: "added",
      label: "New inspections",
      value: formatCount(inspections.added),
      note: addedNote(inspections),
    },
    {
      id: "grades",
      label: "Letter grade changed",
      value: formatCount(grades.changed),
      note: `${formatCount(grades.improved)} improved · ${formatCount(grades.worsened)} worsened`,
    },
    {
      id: "closures",
      label: "Closed by DOHMH",
      value: formatCount(closures.total),
      note: `${formatCount(closures.reopened)} already re-opened`,
    },
    {
      id: "new",
      label: "New permits listed",
      value: formatCount(restaurants.new_listings),
      note: `${formatCount(restaurants.new_not_yet_inspected)} not yet inspected`,
    },
    {
      id: "removed",
      label: "No longer listed",
      value: formatCount(restaurants.removed_listings),
      note: "Dropped from the DOHMH rolling window",
    },
  ];
}

export function addedNote(inspections) {
  const range =
    `${formatCount(inspections.added_after_previous)} dated ` +
    `${formatDate(inspections.added_first_date)} to ${formatDate(inspections.added_last_date)}`;
  return inspections.added_backfilled
    ? `${range}; ${formatCount(inspections.added_backfilled)} earlier records added late`
    : range;
}

export function gradeMatrixRows(matrix) {
  const grades = ["A", "B", "C"];
  return grades.map((from) => ({
    from,
    cells: grades.map((to) => (from === to ? null : (matrix?.[from]?.[to] ?? 0))),
  }));
}

export function filterRows(rows, { borough = "", direction = "" } = {}) {
  return rows.filter(
    (row) => (!borough || row.boro === borough) && (!direction || row.direction === direction),
  );
}

export function restaurantLink(camis, tool = "risk") {
  return `../restaurant/index.html?tool=${tool}&camis=${encodeURIComponent(camis)}`;
}

export function closureStatus(row) {
  return row.reopened_on ? `Re-opened ${formatDate(row.reopened_on)}` : "No re-opening on record";
}

export function retiredNote(retired) {
  if (!retired?.total) return "";
  return (
    `${formatCount(retired.total)} older inspection records left the dataset: ` +
    `${formatCount(retired.aged_out)} were removed for restaurants that are still listed ` +
    `(mostly old records leaving DOHMH's rolling window) and ` +
    `${formatCount(retired.restaurant_left)} belonged to restaurants no longer listed.`
  );
}
