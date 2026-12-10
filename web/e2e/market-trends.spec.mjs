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

// Sign-in comes from tools/restaurant/lib/auth.mjs; these tests stand in a fake module so the
// panel can be checked whether or not the login build is deployed alongside.
const FAKE_AUTH = (session) => `
const session = ${JSON.stringify(session)};
export const auth = {
  configured: true,
  getSession: () => session,
  signOut: async () => {},
  onAuthChange: () => () => {},
  authHeaders: async () => (session ? { apikey: "pk", Authorization: "Bearer " + session.access_token } : {}),
  signInUrl: (next) => "/login.html?next=" + encodeURIComponent(next),
};`;

async function fakeAuth(page, session) {
  await page.route("**/tools/restaurant/lib/auth.mjs", (route) =>
    route.fulfill({ contentType: "text/javascript", body: FAKE_AUTH(session) }),
  );
  await page.route("**/tools/restaurant/lib/auth-config.mjs", (route) =>
    route.fulfill({ contentType: "text/javascript", body: 'export const SUPABASE_URL = "https://news.test";\nexport const SUPABASE_PUBLISHABLE_KEY = "pk";' }),
  );
}

test("news download asks signed-out visitors to sign in and offers no form", async ({ page }) => {
  await fakeAuth(page, null);
  await page.goto(`${SITE}/tools/market-trends/index.html`);
  const panel = page.locator("#news-download");
  await expect(panel.getByRole("link", { name: "Sign in" })).toHaveAttribute("href", /^\/login\.html\?next=/);
  await expect(page.locator("#news-download-form")).toBeHidden();
});

test("signed-in users download the news list as CSV with their token", async ({ page }) => {
  await fakeAuth(page, { access_token: "tok", user: { email: "owner@example.com" } });
  let request;
  await page.route("https://news.test/**", (route) => {
    request = route.request();
    route.fulfill({
      contentType: "application/json",
      body: JSON.stringify([
        { published_at: "2026-12-04T16:54:00+00:00", title: "Best bagels, ranked", publisher: "Eater NY", url: "https://example.com/a", discover_topics: ["bagel shop"], watch_topics: [] },
      ]),
    });
  });
  await page.goto(`${SITE}/tools/market-trends/index.html`);
  await expect(page.locator("#news-download-form")).toBeVisible();
  const [download] = await Promise.all([page.waitForEvent("download"), page.getByRole("button", { name: "Download news" }).click()]);
  expect(download.suggestedFilename()).toMatch(/^nyc-food-news_all-topics_14d_\d{4}-\d{2}-\d{2}\.csv$/);
  expect(request.headers().authorization).toBe("Bearer tok");
  expect(request.url()).toContain("/rest/v1/trend_news_articles?");
  await expect(page.locator("#news-download-status")).toHaveText("Downloaded 1 headlines.");
  await noSideScroll(page);
});

test("news download says it is unavailable while sign-in has no key", async ({ page }) => {
  await page.route("**/tools/restaurant/lib/auth-config.mjs", (route) =>
    route.fulfill({ contentType: "text/javascript", body: 'export const SUPABASE_URL = "https://news.test";\nexport const SUPABASE_PUBLISHABLE_KEY = "";' }),
  );
  await page.goto(`${SITE}/tools/market-trends/index.html`);
  await expect(page.locator("html")).toHaveAttribute("data-auth-state", "disabled");
  await expect(page.locator("#news-download-gate")).toHaveText("News download opens once sign-in is available on this site.");
  await expect(page.locator("#news-download-form")).toBeHidden();
});
