import { expect, test } from "@playwright/test";

const SITE = "http://127.0.0.1:4174";
const VERSION = { snapshot_id: "20261104T160158Z", enrichment_id: "20261110T031004Z", data_as_of_date: "2026-10-30" };

async function stubDataService(page) {
  const actions = [];
  await page.route("**/functions/v1/restaurant-comparison**", (route) => {
    actions.push(new URL(route.request().url()).searchParams.get("action"));
    return route.fulfill({ status: 200, contentType: "application/json", body: JSON.stringify({ dataVersion: VERSION, neighborhoods: [] }) });
  });
  return actions;
}

test("home leads with three decisions and dates every data source", async ({ page }) => {
  await stubDataService(page);
  await page.goto(`${SITE}/index.html?lang=en`);
  await expect(page.locator("#cover-heading")).toContainText("decide where to open");
  const starts = page.locator(".start-card");
  await expect(starts).toHaveCount(3);
  await expect(starts.locator(".start-tag")).toHaveText(["Compare", "Risk", "Opportunity"]);
  const stamp = page.locator(".data-stamp");
  await expect(stamp).toContainText("Inspections");
  await expect(stamp).toContainText("Oct 30, 2026");
  await expect(stamp).toContainText("News");
  await expect(page.locator("#account")).toContainText("Every tool and every score is open without an account.");
});

test("every page carries the data-as-of line and the language menu", async ({ page }) => {
  await stubDataService(page);
  const pages = [
    ["/tools/restaurant/index.html?tool=risk", "Inspections"],
    ["/tools/market-trends/index.html", "News"],
    ["/tools/neighborhood/index.html", "Neighborhood data"],
    ["/tools/changes/index.html", "Snapshots compared"],
    ["/tools/assistant/index.html", "Inspections"],
    ["/about.html", "Inspections"],
  ];
  for (const [path, label] of pages) {
    await page.goto(`${SITE}${path}`);
    await expect(page.locator(".data-stamp"), path).toContainText(label);
    await expect(page.locator("[data-lang-switch] select"), path).toHaveCount(1);
  }
});

test("Chinese reaches the pages that used to stay in English", async ({ page }) => {
  await stubDataService(page);
  for (const path of ["/tools/changes/index.html", "/tools/assistant/index.html"]) {
    await page.goto(`${SITE}${path}?lang=zh`);
    await expect(page.locator(".tool-switch")).toContainText("餐厅比较");
    await expect(page.locator(".data-stamp")).toContainText("数据截至");
  }
});

test("phones get ranked lists as cards", async ({ page, isMobile }) => {
  test.skip(!isMobile, "card layout is for phones");
  await page.goto(`${SITE}/tools/neighborhood/index.html?lang=en`);
  const firstRow = page.locator("#ranking-body tr").first();
  await expect(firstRow).toBeVisible();
  await expect(page.locator("#ranking thead")).toHaveCSS("position", "absolute");
  await expect(firstRow.locator("td[data-label='Residents']")).toBeVisible();
  await expect(firstRow.locator(".why-inline")).toContainText("Mostly");
});
