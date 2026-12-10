import { expect, test } from "@playwright/test";

// Members-only features on the published site: Neighborhood opportunity and the analytics
// assistant show a sign-in card to signed-out visitors and work for signed-in users. Supabase
// Auth is never called: auth-config.mjs gets a test key and the session sits in localStorage.
const SITE = "http://127.0.0.1:4174";
const TOKEN = "e2e.member.token";

async function withKey(page, key = "sb_publishable_e2e") {
  await page.route("**/lib/auth-config.mjs", (route) =>
    route.fulfill({
      contentType: "text/javascript",
      body: `export const SUPABASE_URL = "https://imxisobtuataudxfpuyf.supabase.co";\nexport const SUPABASE_PUBLISHABLE_KEY = "${key}";\n`,
    }),
  );
}

async function signedIn(page) {
  await withKey(page);
  await page.addInitScript((token) => {
    localStorage.setItem("ri-auth-session", JSON.stringify({
      access_token: token,
      refresh_token: "e2e-refresh",
      expires_at: Math.floor(Date.now() / 1000) + 3600,
      user: { id: "u1", email: "owner@example.com" },
    }));
  }, TOKEN);
}

function watchRequests(page, pattern) {
  const seen = [];
  page.on("request", (request) => {
    if (pattern.test(request.url())) seen.push(request);
  });
  return seen;
}

async function stubAssistant(page) {
  const asked = [];
  await page.route("**/functions/v1/analytics-assistant", async (route) => {
    const request = route.request();
    if (request.method() === "GET") {
      return route.fulfill({ contentType: "application/json", body: JSON.stringify({ configured: true, model: "m", provider: "p.test", signInRequired: true }) });
    }
    asked.push(request);
    const ok = request.headers().authorization === `Bearer ${TOKEN}`;
    return route.fulfill(ok
      ? { contentType: "application/json", body: JSON.stringify({ answer: "Astoria has the most outdoor dining.", sources: [], model: "m", toolCalls: 0, elapsedMs: 5 }) }
      : { status: 401, contentType: "application/json", body: JSON.stringify({ error: "Sign in to use this feature. An account is free." }) });
  });
  return asked;
}

test("signed-out visitors see a sign-in card instead of Neighborhood opportunity", async ({ page }) => {
  await withKey(page);
  const data = watchRequests(page, /neighborhood_opportunity\.json/);
  await page.goto(`${SITE}/tools/neighborhood/index.html?lang=en`);
  const lock = page.locator("#opportunity-lock");
  await expect(lock).toBeVisible();
  await expect(lock.getByRole("link", { name: "Sign in or create an account" })).toHaveAttribute(
    "href",
    "/login.html?next=%2Ftools%2Fneighborhood%2Findex.html%3Flang%3Den",
  );
  await expect(page.locator(".no-layout")).toBeHidden();
  await expect(page.locator("#data-source")).toHaveText("Sign in to load");
  await page.waitForTimeout(300);
  expect(data).toHaveLength(0);
});

test("signed-in users get the neighborhood ranking", async ({ page }) => {
  await signedIn(page);
  await page.goto(`${SITE}/tools/neighborhood/index.html?lang=en&cuisine=Thai&borough=Queens`);
  await expect(page.locator("#opportunity-lock")).toBeHidden();
  await expect(page.locator("#ranking-body tr").first()).toBeVisible();
  await expect(page.locator("#cuisine-select")).toHaveValue("Thai");
});

test("the page opens without an account when the site has no sign-in", async ({ page }) => {
  await withKey(page, "");
  await page.goto(`${SITE}/tools/neighborhood/index.html?lang=en`);
  await expect(page.locator("html")).toHaveAttribute("data-auth-state", "disabled");
  await expect(page.locator("#opportunity-lock")).toBeHidden();
  await expect(page.locator("#ranking-body tr").first()).toBeVisible();
});

test("the assistant asks signed-out visitors to sign in", async ({ page }) => {
  await withKey(page);
  const asked = await stubAssistant(page);
  await page.goto(`${SITE}/tools/assistant/index.html?lang=en`);
  await expect(page.locator("#assistant-lock")).toBeVisible();
  await expect(page.locator("#ask-form")).toBeHidden();
  expect(asked).toHaveLength(0);
});

test("signed-in users ask the assistant with their token", async ({ page }) => {
  await signedIn(page);
  const asked = await stubAssistant(page);
  await page.goto(`${SITE}/tools/assistant/index.html?lang=en`);
  await expect(page.locator("#assistant-lock")).toBeHidden();
  await page.locator("#question").fill("Which neighborhoods in Queens have the most outdoor dining?");
  await page.getByRole("button", { name: "Ask", exact: true }).click();
  await expect(page.locator(".aa-answer-body").first()).toContainText("Astoria has the most outdoor dining.");
  expect(asked).toHaveLength(1);
  expect(asked[0].headers().authorization).toBe(`Bearer ${TOKEN}`);
});

test("a session that can no longer refresh ends and brings back the sign-in card", async ({ page }) => {
  await signedIn(page);
  await page.route("https://imxisobtuataudxfpuyf.supabase.co/auth/v1/**", (route) =>
    route.fulfill({ status: 400, contentType: "application/json", body: JSON.stringify({ error_code: "refresh_token_not_found" }) }),
  );
  await page.addInitScript(() => {
    const stored = JSON.parse(localStorage.getItem("ri-auth-session"));
    stored.expires_at = Math.floor(Date.now() / 1000) - 10;
    localStorage.setItem("ri-auth-session", JSON.stringify(stored));
  });
  const asked = await stubAssistant(page);
  await page.goto(`${SITE}/tools/assistant/index.html?lang=en`);
  await expect(page.locator("html")).toHaveAttribute("data-auth-state", "signed-out");
  await expect(page.locator("#assistant-lock")).toBeVisible();
  await expect(page.locator("#ask-form")).toBeHidden();
  expect(asked).toHaveLength(0);
});

test("home lists what a free account unlocks and badges the members-only tools", async ({ page }) => {
  await withKey(page);
  await page.goto(`${SITE}/index.html?lang=en`);
  await expect(page.locator("#account .signin-list")).toContainText("Neighborhood opportunity");
  await expect(page.locator(".start-card .signin-badge")).toHaveCount(1);
  await expect(page.locator(".start-card .signin-badge")).toBeVisible();
});
