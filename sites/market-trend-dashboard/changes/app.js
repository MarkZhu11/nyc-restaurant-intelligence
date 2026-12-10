import {
  BOROUGHS,
  closureStatus,
  filterRows,
  formatCount,
  formatDate,
  gradeMatrixRows,
  headline,
  restaurantLink,
  retiredNote,
  snapshotDate,
  summaryStats,
} from "./lib/changes.mjs";
import { boroughBadge } from "../restaurant/lib/borough.mjs";

function boroughHeader(name) {
  const th = element("th", null, name === "Unknown" ? "Borough not recorded" : name);
  const badge = boroughBadge(name, { size: "sm" });
  if (badge) {
    th.classList.add("with-borough-cell");
    th.prepend(badge, " ");
  }
  return th;
}

const PAGE_SIZE = 50;
const STATE = { report: null, list: "grade_changes", borough: "", direction: "", showAll: false };
const $ = (selector) => document.querySelector(selector);

function element(tag, className, text) {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (text != null) node.textContent = text;
  return node;
}

function cell(text, className) {
  return element("td", className, text);
}

function nameCell(row) {
  const td = element("td");
  const link = element("a", null, row.dba || row.camis);
  link.href = restaurantLink(row.camis);
  td.append(link, element("div", "no-sub mono", `${row.camis} · ${row.cuisine ?? "—"}`));
  return td;
}

function gradeBadge(grade) {
  const td = element("td", "num");
  td.append(element("span", "ch-grade", grade));
  return td;
}

const LISTS = {
  grade_changes: {
    headers: ["Restaurant", "Borough", "#Before", "#After", "#Graded on"],
    sub: (n) =>
      `${formatCount(n)} restaurants whose latest A, B or C grade differs from the previous ` +
      "snapshot. Open a restaurant to see its full risk breakdown.",
    row: (r) => [
      nameCell(r),
      cell(r.boro),
      gradeBadge(r.from_grade),
      gradeBadge(r.to_grade),
      cell(formatDate(r.graded_on), "num mono"),
    ],
  },
  closures: {
    headers: ["Restaurant", "Borough", "#Closed on", "Status"],
    sub: (n) =>
      `${formatCount(n)} DOHMH closure actions recorded in this period. A closure is an ` +
      "enforcement action, not a permanent shutdown.",
    row: (r) => [
      nameCell(r),
      cell(r.boro),
      cell(formatDate(r.closed_on), "num mono"),
      cell(closureStatus(r)),
    ],
  },
  new_listings: {
    headers: ["Restaurant", "Borough", "ZIP", "Status"],
    sub: (n) =>
      `${formatCount(n)} permit records that were not in the previous snapshot. Most have not ` +
      "been inspected yet, so they have no score.",
    row: (r) => [
      nameCell(r),
      cell(r.boro),
      cell(r.zipcode ?? "—", "mono"),
      cell(r.not_yet_inspected ? "Not yet inspected" : "Inspected"),
    ],
  },
};

function renderSummary(report) {
  $("#lede").textContent =
    `${headline(report)}. Compares the DOHMH data published on ` +
    `${snapshotDate(report.previous.snapshot_id)} with the update of ` +
    `${snapshotDate(report.current.snapshot_id)}.`;
  $("#stats").replaceChildren(
    ...summaryStats(report).map((stat) => {
      const div = element("div");
      div.append(
        element("dt", null, stat.label),
        element("dd", "mono", stat.value),
        element("small", null, stat.note),
      );
      return div;
    }),
  );
  $("#retired-note").textContent = retiredNote(report.inspections.retired);

  $("#borough-body").replaceChildren(
    ...Object.entries(report.by_borough).map(([name, row]) => {
      const tr = element("tr");
      tr.append(
        boroughHeader(name),
        cell(formatCount(row.added_inspections), "num mono"),
        cell(formatCount(row.grades_improved), "num mono"),
        cell(formatCount(row.grades_worsened), "num mono"),
        cell(formatCount(row.closures), "num mono"),
        cell(formatCount(row.new_listings), "num mono"),
        cell(formatCount(row.removed_listings), "num mono"),
      );
      tr.firstChild.scope = "row";
      return tr;
    }),
  );

  $("#matrix-body").replaceChildren(
    ...gradeMatrixRows(report.grades.matrix).map(({ from, cells }) => {
      const tr = element("tr");
      const th = element("th", null, from);
      th.scope = "row";
      tr.append(th);
      cells.forEach((value, i) => {
        const to = ["A", "B", "C"][i];
        if (value == null) {
          tr.append(cell("—", "num no-muted"));
          return;
        }
        const better = to < from;
        tr.append(cell(formatCount(value), `num mono ${value ? (better ? "is-up" : "is-down") : ""}`));
      });
      return tr;
    }),
  );
  const first = report.grades.first_grades;
  $("#first-grades").textContent =
    `Green is an improvement, amber a decline. Restaurants graded for the first time: ` +
    `A ${formatCount(first.A)}, B ${formatCount(first.B)}, C ${formatCount(first.C)}.`;

  $("#limitations").replaceChildren(...report.limitations.map((t) => element("li", null, t)));
  const items = [
    ["Previous", `${report.previous.snapshot_id} · data through ${formatDate(report.previous.data_through)}`],
    ["Current", `${report.current.snapshot_id} · data through ${formatDate(report.current.data_through)}`],
    ["Built", formatDate(report.generated_at_utc)],
    ["Source", "DOHMH Restaurant Inspection Results (43nn-pn8j)"],
  ];
  $("#provenance").replaceChildren(
    ...items.flatMap(([k, v]) => [element("dt", null, k), element("dd", "mono", v)]),
  );
}

function renderList() {
  const config = LISTS[STATE.list];
  const all = filterRows(STATE.report.lists[STATE.list], {
    borough: STATE.borough,
    direction: STATE.list === "grade_changes" ? STATE.direction : "",
  });
  const rows = STATE.showAll ? all : all.slice(0, PAGE_SIZE);
  $("#list-sub").textContent = config.sub(all.length);
  const headRow = element("tr");
  headRow.append(...config.headers.map((h) => {
    const numeric = h.startsWith("#");
    const th = element("th", numeric ? "num" : null, numeric ? h.slice(1) : h);
    th.scope = "col";
    return th;
  }));
  $("#list-head").replaceChildren(headRow);
  $("#list-body").replaceChildren(
    ...(rows.length
      ? rows.map((r) => {
          const tr = element("tr");
          const cells = config.row(r);
          cells.forEach((td, i) => {
            if (i === 0) td.classList.add("card-title");
            else td.dataset.label = config.headers[i].replace(/^#/, "");
          });
          tr.append(...cells);
          return tr;
        })
      : [(() => {
          const tr = element("tr");
          const td = cell("Nothing matches these filters.", "no-muted");
          td.colSpan = config.headers.length;
          const reset = element("button", "linklike", "Show every borough and direction");
          reset.type = "button";
          reset.addEventListener("click", () => {
            STATE.borough = "";
            STATE.direction = "";
            $("#borough-filter").value = "";
            $("#direction-filter").value = "";
            renderList();
          });
          const hint = element("p", "next-step", "Try another list above, or ");
          hint.append(reset, document.createTextNode("."));
          td.append(hint);
          tr.append(td);
          return tr;
        })()]),
  );
  const more = $("#show-more");
  more.hidden = all.length <= PAGE_SIZE;
  more.textContent = STATE.showAll ? "Show fewer" : `Show all ${formatCount(all.length)}`;
  $("#direction-field").hidden = STATE.list !== "grade_changes";
  for (const tab of document.querySelectorAll(".ch-tabs button")) {
    const selected = tab.dataset.list === STATE.list;
    tab.setAttribute("aria-selected", String(selected));
    if (selected) $("#panel").setAttribute("aria-labelledby", tab.id);
  }
}

function bind() {
  const boroughSelect = $("#borough-filter");
  for (const name of BOROUGHS) boroughSelect.append(new Option(name, name));
  boroughSelect.addEventListener("change", () => {
    STATE.borough = boroughSelect.value;
    STATE.showAll = false;
    renderList();
  });
  $("#direction-filter").addEventListener("change", (event) => {
    STATE.direction = event.target.value;
    STATE.showAll = false;
    renderList();
  });
  for (const tab of document.querySelectorAll(".ch-tabs button")) {
    tab.addEventListener("click", () => {
      STATE.list = tab.dataset.list;
      STATE.showAll = false;
      renderList();
    });
  }
  $("#show-more").addEventListener("click", () => {
    STATE.showAll = !STATE.showAll;
    renderList();
  });
}

async function main() {
  try {
    const response = await fetch("./data/snapshot_changes.json");
    if (!response.ok) throw new Error(`snapshot_changes.json ${response.status}`);
    STATE.report = await response.json();
  } catch (error) {
    $("#lede").textContent = `The comparison could not be loaded (${error.message}).`;
    const next = element("ul", "next-step-list");
    const retry = element("button", "linklike", "Reload this page");
    retry.type = "button";
    retry.addEventListener("click", () => window.location.reload());
    const retryItem = element("li");
    retryItem.append(retry, document.createTextNode(". The file is rebuilt with every data update, so a second try usually works."));
    const risk = element("a", null, "Look up a single restaurant in the risk analyzer");
    risk.href = "../restaurant/index.html?tool=risk";
    const riskItem = element("li");
    riskItem.append(risk, document.createTextNode(", which reads the live inspection data."));
    next.append(retryItem, riskItem);
    $("#lede").after(next);
    return;
  }
  bind();
  renderSummary(STATE.report);
  renderList();
}

main();
