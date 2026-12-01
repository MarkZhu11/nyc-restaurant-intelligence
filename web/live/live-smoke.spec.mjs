import { expect, test } from "@playwright/test";

// Smoke test of the published site. SITE_URL is the Cloudflare Pages address.
const SITE = (process.env.SITE_URL || "").replace(/\/$/, "");
const PAGES = [
  "/index.html",
  "/about.html",
  "/tools/restaurant/index.html?tool=comparison",
  "/tools/restaurant/index.html?tool=risk",
  "/tools/restaurant/index.html?tool=report",
  "/tools/market-trends/index.html",
  "/tools/market-trends/method.html",
  "/tools/neighborhood/index.html",
  "/tools/changes/index.html",
  "/tools/assistant/index.html",
];

test.skip(!SITE, "set SITE_URL to the published address");

for (const path of PAGES) {
  test(`${path} opens without login and loads its data`, async ({ page }) => {
    const failures = [];
    const errors = [];
    page.on("pageerror", (error) => errors.push(error.message));
    page.on("response", (response) => {
      if (response.status() >= 400) failures.push(`${response.status()} ${response.url()}`);
    });
    const response = await page.goto(`${SITE}${path}`);
    expect(response.status(), path).toBeLessThan(400);
    await page.waitForLoadState("networkidle");
    await expect(page.locator("body")).not.toContainText(/sign in|log in/i);
    expect(errors, `${path} script errors`).toEqual([]);
    expect(failures, `${path} failed requests`).toEqual([]);
    const overflow = await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth);
    expect(overflow).toBeLessThanOrEqual(1);
  });
}

test("the home page shows the cover and a card for every tool", async ({ page }) => {
  await page.goto(`${SITE}/`);
  await expect(page.locator("img.cover-art")).toBeVisible();
  expect(await page.locator("img.cover-art").evaluate((img) => img.naturalWidth)).toBeGreaterThan(0);
  await expect(page.locator(".tool-card")).toHaveCount(8);
});

test("the trend board data is fresh and sent with a short cache", async ({ request }) => {
  const response = await request.get(`${SITE}/tools/market-trends/data/market_trend_board.json`);
  expect(response.status()).toBe(200);
  const board = await response.json();
  const age = (Date.now() - Date.parse(board.as_of)) / 86_400_000;
  expect(age, "board is at most 3 days old").toBeLessThanOrEqual(3);
  expect(response.headers()["cache-control"] || "").toMatch(/max-age=\d+/);
});

test("the Market Trends tabs work on the live site", async ({ page }) => {
  await page.goto(`${SITE}/tools/market-trends/index.html`);
  await expect(page.getByRole("heading", { name: "This week in NYC food" })).toBeVisible();
  await page.getByRole("tab", { name: "Watchlist" }).click();
  await expect(page.locator(".verdict-pill").first()).toHaveText(/Rising|Steady|Cooling/);
  await page.getByRole("tab", { name: "Policy keywords" }).click();
  await expect(page.locator("#policy-summary")).toContainText("policy documents");
});
