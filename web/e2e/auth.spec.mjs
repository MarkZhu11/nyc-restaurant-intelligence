import { expect, test } from "@playwright/test";

// The published site, with Supabase Auth mocked: auth-config.mjs is swapped for a test key (or an
// empty one), so no test ever calls the real project.
const SITE = "http://127.0.0.1:4174";
const KEY = "sb_publishable_e2e";
const EMAIL = "owner@example.com";

async function withKey(page, key = KEY) {
  await page.route("**/lib/auth-config.mjs", (route) =>
    route.fulfill({
      contentType: "text/javascript",
      body: `export const SUPABASE_URL = "https://imxisobtuataudxfpuyf.supabase.co";\nexport const SUPABASE_PUBLISHABLE_KEY = "${key}";\n`,
    }),
  );
}

async function mockAuth(page) {
  const seen = [];
  await page.route("https://imxisobtuataudxfpuyf.supabase.co/auth/v1/**", async (route) => {
    const request = route.request();
    const url = new URL(request.url());
    seen.push(`${request.method()} ${url.pathname}`);
    expect(request.headers().apikey).toBe(KEY);
    const now = Math.floor(Date.now() / 1000);
    if (url.pathname.endsWith("/token")) {
      const body = request.postDataJSON();
      if (body.password !== "correct-horse") {
        return route.fulfill({
          status: 400,
          contentType: "application/json",
          body: JSON.stringify({ error_code: "invalid_credentials", msg: "Invalid login credentials" }),
        });
      }
      return route.fulfill({
        contentType: "application/json",
        body: JSON.stringify({
          access_token: "e2e-access",
          refresh_token: "e2e-refresh",
          expires_in: 3600,
          expires_at: now + 3600,
          user: { id: "u1", email: body.email },
        }),
      });
    }
    if (url.pathname.endsWith("/logout")) return route.fulfill({ status: 204, body: "" });
    return route.fulfill({ status: 404, body: "{}" });
  });
  return seen;
}

test("without a key the site hides sign-in and the page says so", async ({ page }) => {
  await withKey(page, "");
  await page.goto(`${SITE}/index.html`);
  await expect(page.locator("html")).toHaveAttribute("data-auth-state", "disabled");
  await expect(page.locator(".ri-auth")).toHaveCount(0);
  await page.goto(`${SITE}/login.html`);
  await expect(page.locator("#auth-message")).toContainText("not set up");
  await expect(page.locator("#auth-form")).toBeHidden();
});

test("sign in from a tool page, come back to it, then sign out", async ({ page, isMobile }) => {
  await withKey(page);
  const seen = await mockAuth(page);
  await page.goto(`${SITE}/tools/market-trends/index.html`);
  await expect(page.locator("html")).toHaveAttribute("data-auth-state", "signed-out");
  // The app-bar link; the Discover tab also has a "Sign in" link in its news download panel.
  const signIn = page.locator(".ri-auth-signin").first();
  await expect(signIn).toHaveAttribute("href", "/login.html?next=%2Ftools%2Fmarket-trends%2Findex.html");
  await signIn.click();

  await page.getByLabel("Email").fill(EMAIL);
  await page.getByLabel("Password").fill("wrong-password");
  await page.locator("#auth-submit").click();
  await expect(page.locator("#auth-message")).toHaveText("Email or password is wrong.");

  await page.getByLabel("Password").fill("correct-horse");
  await page.locator("#auth-submit").click();
  await expect(page).toHaveURL(/\/tools\/market-trends\/index\.html$/);
  await expect(page.locator("html")).toHaveAttribute("data-auth-state", "signed-in");
  await expect(page.locator(".ri-auth-user").first()).toHaveText(EMAIL);

  // Other pages share the session.
  await page.goto(`${SITE}/tools/restaurant/index.html?tool=comparison`);
  await expect(page.locator("html")).toHaveAttribute("data-auth-state", "signed-in");
  const token = await page.evaluate(() => window.RIAuth.getAccessToken());
  expect(token).toBe("e2e-access");

  if (isMobile) {
    // Phones show a letter badge that opens the account page, which has the sign-out button.
    await page.locator(".ri-auth-badge").first().click();
    await expect(page.locator("#done-email")).toHaveText(EMAIL);
  }
  await page.getByRole("button", { name: "Sign out" }).first().click();
  await expect(page.locator("html")).toHaveAttribute("data-auth-state", "signed-out");
  await expect.poll(() => seen).toContain("POST /auth/v1/logout");
});

test("data-auth marks content for signed-in or signed-out visitors", async ({ page }) => {
  await withKey(page);
  await mockAuth(page);
  await page.goto(`${SITE}/index.html`);
  await page.evaluate(() => {
    document.body.insertAdjacentHTML(
      "beforeend",
      '<p id="in" data-auth="signed-in">download</p><p id="out" data-auth="signed-out">sign in to download</p>',
    );
  });
  await expect(page.locator("#in")).toBeHidden();
  await expect(page.locator("#out")).toBeVisible();
  await page.evaluate(() => window.RIAuth.signIn("owner@example.com", "correct-horse"));
  await expect(page.locator("#in")).toBeVisible();
  await expect(page.locator("#out")).toBeHidden();
});
