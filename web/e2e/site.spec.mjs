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

// A signed-in session without calling Supabase Auth: a test key and a stored session.
async function signInAsMember(page) {
  await page.route("**/lib/auth-config.mjs", (route) =>
    route.fulfill({ contentType: "text/javascript", body: 'export const SUPABASE_URL = "https://imxisobtuataudxfpuyf.supabase.co";\nexport const SUPABASE_PUBLISHABLE_KEY = "sb_publishable_e2e";\n' }),
  );
  await page.addInitScript(() => localStorage.setItem("ri-auth-session", JSON.stringify({
    access_token: "e2e.member.token", refresh_token: "r", expires_at: Math.floor(Date.now() / 1000) + 3600, user: { email: "owner@example.com" },
  })));
}

test("home leads with three decisions and dates every data source", async ({ page }) => {
  await stubDataService(page);
  await page.goto(`${SITE}/index.html?lang=en`);
  await expect(page.locator("#cover-heading")).toHaveText("NYC Restaurant Intelligence");
  await expect(page.locator(".cover-sign")).toHaveText("Explore the five boroughs.");
  await expect(page.locator("#cover-purpose")).toContainText("decide where to open");
  await expect(page.locator(".borough-line .borough-badge")).toHaveText(["M", "B", "Q", "X", "S"]);
  await expect(page.locator(".borough-line a").last()).toHaveAttribute("href", /borough=Staten%20Island/);
  await expect(page.locator(".route-line")).toHaveCount(5);
  const starts = page.locator(".start-card");
  await expect(starts).toHaveCount(3);
  await expect(starts.locator(".start-tag")).toHaveText(["Compare", "Risk", "Opportunity"]);
  const stamp = page.locator(".data-stamp");
  await expect(stamp).toContainText("Inspections");
  await expect(stamp).toContainText("Oct 30, 2026");
  await expect(stamp).toContainText("News");
  await expect(page.locator("#account")).toContainText("open without an account");
  await expect(page.locator("#account .signin-list li")).toHaveCount(5);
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
    await expect(page.locator(".tool-switch")).toContainText("比较餐厅");
    await expect(page.locator(".data-stamp")).toContainText("数据截至");
  }
});

test("phones get ranked lists as cards", async ({ page, isMobile }) => {
  test.skip(!isMobile, "card layout is for phones");
  await signInAsMember(page); // Neighborhood opportunity is members-only.
  await page.goto(`${SITE}/tools/neighborhood/index.html?lang=en`);
  const firstRow = page.locator("#ranking-body tr").first();
  await expect(firstRow).toBeVisible();
  await expect(page.locator("#ranking thead")).toHaveCSS("position", "absolute");
  await expect(firstRow.locator("td[data-label='Residents']")).toBeVisible();
  await expect(firstRow.locator(".why-inline")).toContainText("Mostly");
});

test("every tool page shares the five-line navigation and marks where you are", async ({ page }) => {
  await stubDataService(page);
  const pages = [
    ["/index.html", null],
    ["/tools/restaurant/index.html?tool=comparison", "Compare restaurants"],
    ["/tools/market-trends/index.html", "Market trends"],
    ["/tools/neighborhood/index.html", "Neighborhoods"],
    ["/tools/changes/index.html", "What changed"],
    ["/tools/assistant/index.html", "AI assistant"],
    ["/design.html", null],
  ];
  for (const [path, current] of pages) {
    await page.goto(`${SITE}${path}${path.includes("?") ? "&" : "?"}lang=en`);
    const nav = page.locator(".subway-nav");
    await expect(nav.locator(".nav-line"), path).toHaveCount(5);
    await expect(nav.locator(".line-badge"), path).toHaveText(["R", "I", "T", "N", "A"]);
    await expect(nav.locator(".tool-tab"), path).toHaveCount(9);
    if (current) await expect(nav.locator(".tool-tab.is-active"), path).toContainText(current);
  }
});

test("borough badges appear next to borough names in the data", async ({ page }) => {
  await signInAsMember(page); // Neighborhood opportunity is members-only.
  await page.goto(`${SITE}/tools/neighborhood/index.html?lang=en`);
  const first = page.locator("#ranking-body tr").first();
  await expect(first.locator(".borough-badge")).toHaveCount(1);
  await expect(first.locator(".borough-badge")).toHaveAttribute("aria-hidden", "true");
});
