import { defineConfig } from "@playwright/test";

// Smoke test of the published site: npx playwright test -c playwright.live.config.mjs
export default defineConfig({
  testDir: "./web/live",
  workers: 2,
  retries: 1,
  reporter: process.env.CI ? [["github"], ["list"]] : "list",
  use: { trace: "off", video: "off", screenshot: "off" },
  projects: [
    { name: "desktop", use: { browserName: "chromium", viewport: { width: 1440, height: 1000 } } },
    {
      name: "phone",
      use: { browserName: "chromium", isMobile: true, hasTouch: true, viewport: { width: 390, height: 844 } },
    },
  ],
});
