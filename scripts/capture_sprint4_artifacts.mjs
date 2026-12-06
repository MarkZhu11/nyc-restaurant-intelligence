import { chromium } from "@playwright/test";
import { resolve } from "node:path";

const productionUrl = process.env.SITE_URL ?? "https://nyc-restaurant-intelligence.yz11501.workers.dev";
const root = resolve(import.meta.dirname, "..");
const desktopScreenshot = resolve(root, "artifacts/browser/sprint4-report-desktop.jpg");
const mobileScreenshot = resolve(root, "artifacts/browser/sprint4-report-mobile.jpg");
const samplePdf = resolve(root, "output/pdf/sprint4_restaurant_health_risk_profile_sample.pdf");

const browser = await chromium.launch({ headless: true });
const evidence = { consoleErrors: [], failedRequests: [], apiResponses: [] };

async function openHealthReport(page) {
  page.on("console", (message) => {
    if (["warning", "error"].includes(message.type())) {
      evidence.consoleErrors.push(`${message.type()}: ${message.text()}`);
    }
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
  await page.locator('[data-tool="report"]').click();
  const report = page.locator("#report-tool");
  await report.locator("#report-search").fill("JOE & JOHN");
  const result = report.locator("#report-search-results .search-result")
    .filter({ hasText: "JOE & JOHN'S PIZZERIA" })
    .first();
  await result.waitFor({ state: "visible" });
  await result.click();
  await report.locator("#report-generate-button").click();
  await report.locator("#report-output").waitFor({ state: "visible" });
  return report;
}

const desktopContext = await browser.newContext({ viewport: { width: 1440, height: 1000 } });
const desktopPage = await desktopContext.newPage();
await openHealthReport(desktopPage);
await desktopPage.locator(".skip-link").evaluate((element) => { element.hidden = true; });
await desktopPage.screenshot({ path: desktopScreenshot, fullPage: true, quality: 88, type: "jpeg" });
await desktopPage.emulateMedia({ media: "print" });
await desktopPage.evaluate(() => document.body.classList.add("printing-report"));
await desktopPage.pdf({
  path: samplePdf,
  format: "Letter",
  margin: { top: "0.45in", right: "0.45in", bottom: "0.45in", left: "0.45in" },
  printBackground: true,
  preferCSSPageSize: true,
});
await desktopContext.close();

const mobileContext = await browser.newContext({
  viewport: { width: 390, height: 844 },
  isMobile: true,
  hasTouch: true,
});
const mobilePage = await mobileContext.newPage();
await openHealthReport(mobilePage);
await mobilePage.locator(".skip-link").evaluate((element) => { element.hidden = true; });
const widths = await mobilePage.evaluate(() => ({
  clientWidth: document.documentElement.clientWidth,
  scrollWidth: document.documentElement.scrollWidth,
}));
await mobilePage.screenshot({ path: mobileScreenshot, fullPage: true, quality: 88, type: "jpeg" });
await mobileContext.close();
await browser.close();

console.log(JSON.stringify({
  ...evidence,
  widths,
  desktopScreenshot,
  mobileScreenshot,
  samplePdf,
}, null, 2));
