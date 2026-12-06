// CSV export shared by the restaurant tools and Neighborhood Opportunity.
// sites/market-trend-dashboard/{neighborhood,trend}/lib/csv.mjs must stay byte-identical
// (web/tests/csv.test.mjs checks it).

export function csvCell(value) {
  if (value === null || value === undefined) return "";
  const text = typeof value === "object" ? JSON.stringify(value) : String(value);
  // A leading =, +, - or @ makes spreadsheet apps evaluate the cell as a formula.
  const safe = /^[=+\-@\t\r]/.test(text) && !/^-?\d+(\.\d+)?$/.test(text) ? `'${text}` : text;
  return /[",\n\r]/.test(safe) ? `"${safe.replaceAll('"', '""')}"` : safe;
}

// columns: [{ key, header?, value?(row) }] or plain keys. Rows become one line each.
export function toCsv(rows, columns) {
  const specs = columns.map((column) => (typeof column === "string" ? { key: column } : column));
  const header = specs.map((spec) => csvCell(spec.header ?? spec.key)).join(",");
  const lines = rows.map((row) =>
    specs.map((spec) => csvCell(spec.value ? spec.value(row) : row?.[spec.key])).join(","),
  );
  return [header, ...lines].join("\n") + "\n";
}

export function csvFilename(...parts) {
  const slug = parts
    .filter((part) => part !== null && part !== undefined && part !== "")
    .map((part) => String(part).trim().replace(/[^A-Za-z0-9._-]+/g, "-").replace(/^-+|-+$/g, ""))
    .filter(Boolean)
    .join("_");
  return `${slug || "export"}.csv`;
}

// Starts a browser download. The BOM lets Excel open UTF-8 names (é, ñ, 中文) correctly.
export function downloadCsv(filename, text) {
  const blob = new Blob(["﻿", text], { type: "text/csv;charset=utf-8" });
  const link = document.createElement("a");
  link.href = URL.createObjectURL(blob);
  link.download = filename;
  document.body.append(link);
  link.click();
  link.remove();
  setTimeout(() => URL.revokeObjectURL(link.href), 0);
}
