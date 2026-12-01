// Temporary: open each tool with real data in Chinese and list text that stayed English.
const { chromium } = require("playwright");
const http = require("http");
const fs = require("fs");
const path = require("path");

const ROOT = path.resolve("sites/market-trend-dashboard/dist");
const TYPES = {
  ".html": "text/html",
  ".js": "text/javascript",
  ".mjs": "text/javascript",
  ".css": "text/css",
  ".json": "application/json",
  ".svg": "image/svg+xml",
};
const server = http
  .createServer((req, res) => {
    const url = new URL(req.url, "http://x");
    let file = path.join(ROOT, decodeURIComponent(url.pathname));
    if (fs.existsSync(file) && fs.statSync(file).isDirectory()) file = path.join(file, "index.html");
    if (!file.startsWith(ROOT) || !fs.existsSync(file)) {
      res.writeHead(404);
      res.end();
      return;
    }
    res.writeHead(200, { "content-type": TYPES[path.extname(file)] || "application/octet-stream" });
    fs.createReadStream(file).pipe(res);
  })
  .listen(4300);

const PAGES = [
  ["comparison", "/tools/restaurant/index.html?tool=comparison&camis=40732665,50009513"],
  ["risk-triage", "/tools/restaurant/index.html?tool=risk&nta=MN0302"],
  ["risk-profile", "/tools/restaurant/index.html?tool=risk&camis=40732665"],
  ["report", "/tools/restaurant/index.html?tool=report&camis=40732665"],
  ["report-health", "/tools/restaurant/index.html?tool=report&camis=40732665", "health"],
  ["report-competitor", "/tools/restaurant/index.html?tool=report&camis=40732665,50009513", "competitor"],
  ["report-neighborhood", "/tools/restaurant/index.html?tool=report&camis=40732665", "neighborhood"],
  ["outdoor", "/tools/restaurant/index.html?tool=outdoor&nta=QN0103"],
  ["neighborhood", "/tools/neighborhood/index.html?cuisine=Thai&borough=Queens"],
  ["changes", "/tools/changes/index.html"],
  ["assistant", "/tools/assistant/index.html"],
  ["about", "/about.html"],
  ["trends", "/tools/market-trends/index.html"],
  ["method", "/tools/market-trends/method.html"],
];

function collect() {
  const out = new Set();
  const skip = (el) => !el || el.closest("script,style,noscript,[data-no-i18n]");
  const english = (text) => /[A-Za-z]{2,}/.test(text) && !/[一-鿿]/.test(text);
  const walker = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
  while (walker.nextNode()) {
    const node = walker.currentNode;
    const text = node.nodeValue.replace(/\s+/g, " ").trim();
    if (text && english(text) && !skip(node.parentElement)) out.add(text);
  }
  for (const el of document.querySelectorAll("[placeholder],[aria-label],[title]")) {
    if (skip(el)) continue;
    for (const name of ["placeholder", "aria-label", "title"]) {
      const text = (el.getAttribute(name) || "").replace(/\s+/g, " ").trim();
      if (text && english(text)) out.add(`@${name}: ${text}`);
    }
  }
  return [...out];
}

(async () => {
  const browser = await chromium.launch();
  const result = {};
  for (const [name, url, reportType] of PAGES) {
    const page = await browser.newPage({ viewport: { width: 1440, height: 1000 } });
    await page.addInitScript(() => localStorage.setItem("ri-lang", "zh"));
    const errors = [];
    page.on("pageerror", (e) => errors.push(e.message));
    await page.goto(`http://127.0.0.1:4300${url}`);
    await page.waitForLoadState("networkidle").catch(() => {});
    await page.waitForTimeout(4000);
    if (reportType) {
      await page.click(`[data-report-type="${reportType}"]`).catch((e) => errors.push(`click type: ${e.message}`));
      await page.waitForTimeout(1500);
      for (const query of reportType === "competitor" ? ["katz", "russ"] : ["katz"]) {
        await page.fill("#report-search", query).catch((e) => errors.push(`search: ${e.message}`));
        await page.locator("#report-tool [role=option]").first().click({ timeout: 15000 }).catch((e) => errors.push(`pick: ${e.message}`));
        await page.waitForTimeout(800);
      }
      for (const box of await page.$$("#report-tool input[type=checkbox]")) await box.check().catch(() => {});
      const button = page.locator("#report-generate-button");
      if (await button.isEnabled().catch(() => false)) {
        await button.click();
        await page.waitForSelector("#report-output:not([hidden])", { timeout: 30000 }).catch((e) => errors.push(`report: ${e.message}`));
        await page.waitForTimeout(3000);
      } else {
        errors.push("generate button disabled");
      }
    }
    for (const d of await page.$$("details")) await d.evaluate((el) => (el.open = true));
    await page.waitForTimeout(500);
    result[name] = { errors, text: await page.evaluate(collect) };
    console.log(`${name}: ${result[name].text.length} English fragments, ${errors.length} errors`);
    await page.close();
  }
  fs.writeFileSync("i18n-crawl.json", JSON.stringify(result, null, 1));
  await browser.close();
  server.close();
})();
