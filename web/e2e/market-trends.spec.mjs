import { expect, test } from "@playwright/test";

// Runs against the built site (sites/market-trend-dashboard/dist) with its committed board data.
const SITE = "http://127.0.0.1:4174";
const BANNED = ["Human review", "Insufficient evidence", "Discovery score", "Decision readiness", "pending review", "evidence confidence"];

async function noSideScroll(page) {
  const overflow = await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth);
  expect(overflow).toBeLessThanOrEqual(1);
}

test("Market Trends opens on Discover and switches to Watchlist and Policy keywords", async ({ page }) => {
  await page.goto(`${SITE}/tools/market-trends/index.html`);
  await expect(page.getByRole("tab", { name: "Discover" })).toHaveAttribute("aria-selected", "true");
  await expect(page.getByRole("heading", { name: "This week in NYC food" })).toBeVisible();
  await expect(page.locator("#pulse-strip .pulse-stat").first()).toBeVisible();
  await noSideScroll(page);

  await page.getByRole("tab", { name: "Watchlist" }).click();
  await expect(page).toHaveURL(/#watchlist$/);
  const rows = page.locator("#topic-rows > .topic-row");
  await expect(rows.first()).toBeVisible();
  await rows.first().click();
  await expect(page.locator(".topic-detail")).toBeVisible();
  await expect(page.locator(".verdict-pill").first()).toHaveText(/Rising|Steady|Cooling/);

  await page.getByRole("tab", { name: "Policy keywords" }).click();
  await expect(page.locator("#policy-summary")).toContainText("policy documents");
  await expect(page.locator("#view-discover")).toBeHidden();
  await noSideScroll(page);
});

test("the method page lists the rules and every source with a link", async ({ page }) => {
  await page.goto(`${SITE}/tools/market-trends/method.html`);
  await expect(page.locator("#rules-table table tbody tr")).toHaveCount(3);
  const sources = page.locator("#sources-table tbody tr");
  expect(await sources.count()).toBeGreaterThanOrEqual(5);
  await expect(sources.first().locator("a")).toHaveAttribute("href", /^https:\/\//);
  await noSideScroll(page);
});

test("no page on the site shows the removed review and evidence labels", async ({ page }) => {
  for (const path of ["/index.html", "/about.html", "/tools/market-trends/index.html", "/tools/market-trends/method.html"]) {
    await page.goto(`${SITE}${path}`);
    await page.waitForLoadState("networkidle");
    const text = await page.locator("body").innerText();
    for (const banned of BANNED) expect(text, `${path} shows "${banned}"`).not.toContain(banned);
  }
});
