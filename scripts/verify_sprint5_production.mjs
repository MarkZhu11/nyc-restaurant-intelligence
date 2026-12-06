import { chromium } from "@playwright/test";

const productionUrl = process.env.SITE_URL ?? "https://nyc-restaurant-intelligence.yz11501.workers.dev";
const browser = await chromium.launch({ headless: true });

async function verify(viewport) {
  const context = await browser.newContext(viewport);
  const page = await context.newPage();
  const evidence = {
    applicationConsoleErrors: [],
    platformCspBlocks: [],
    failedRequests: [],
    apiResponses: [],
  };
  const observedConsoleErrors = [];

  page.on("console", (message) => {
    if (message.type() === "error") observedConsoleErrors.push(message.text());
  });
  page.on("requestfailed", (request) => {
    evidence.failedRequests.push(`${request.url()} · ${request.failure()?.errorText ?? "failed"}`);
  });
  page.on("response", (response) => {
    if (response.url().includes("/functions/v1/restaurant-comparison")) {
      evidence.apiResponses.push({ status: response.status(), url: response.url() });
    }
  });

  await page.goto(productionUrl, { waitUntil: "networkidle" });
  const hostingChallengePresent = await page.locator("script").evaluateAll((scripts) => (
    scripts.some((script) => script.textContent?.includes("__CF$cv$params"))
  ));
  observedConsoleErrors.forEach((message) => {
    const isHostingCspBlock = hostingChallengePresent
      && message.includes("Executing inline script violates")
      && message.includes("script-src 'self'");
    evidence[isHostingCspBlock ? "platformCspBlocks" : "applicationConsoleErrors"].push(message);
  });
  if ((await page.locator(".release-pill").textContent())?.trim() !== "Sprint 5 Beta") {
    throw new Error("Production is not serving the Sprint 5 release marker.");
  }

  await page.locator('[data-tool="report"]').click();
  const report = page.locator("#report-tool");
  await report.locator("#report-client-name").fill("Sprint 5 QA Client");
  await report.locator("#report-analyst-note").fill("Production verification note.");
  await report.getByRole("checkbox", { name: "Recent inspection history" }).uncheck();
  await report.locator("#report-search").fill("JOE & JOHN");
  const result = report.locator("#report-search-results .search-result")
    .filter({ hasText: "JOE & JOHN'S PIZZERIA" })
    .first();
  await result.waitFor({ state: "visible" });
  await result.click();
  await report.locator("#report-generate-button").click();
  const output = report.locator("#report-output");
  await output.waitFor({ state: "visible" });

  const checks = {
    clientLine: (await output.locator("#report-client-line").textContent())?.trim(),
    analystNote: (await output.locator("#report-analyst-note-output").textContent())?.trim(),
    historySectionCount: await output.getByRole("heading", { name: "Recent inspection history" }).count(),
    snapshotSectionCount: await output.getByRole("heading", { name: "Current snapshot" }).count(),
    printButtonVisible: await report.locator("#report-print-button").isVisible(),
    clientWidth: await page.evaluate(() => document.documentElement.clientWidth),
    scrollWidth: await page.evaluate(() => document.documentElement.scrollWidth),
  };

  if (
    checks.clientLine !== "Prepared for Sprint 5 QA Client"
    || checks.analystNote !== "Production verification note."
    || checks.historySectionCount !== 0
    || checks.snapshotSectionCount !== 1
    || !checks.printButtonVisible
    || checks.clientWidth !== checks.scrollWidth
    || evidence.applicationConsoleErrors.length
    || evidence.failedRequests.length
    || evidence.apiResponses.some((response) => response.status !== 200)
  ) {
    throw new Error(`Production verification failed: ${JSON.stringify({ checks, evidence })}`);
  }

  await context.close();
  return { checks, evidence };
}

try {
  const desktop = await verify({ viewport: { width: 1440, height: 1000 } });
  const mobile = await verify({
    viewport: { width: 390, height: 844 },
    isMobile: true,
    hasTouch: true,
  });
  console.log(JSON.stringify({ productionUrl, desktop, mobile }, null, 2));
} finally {
  await browser.close();
}
