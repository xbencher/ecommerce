import { defineConfig, devices } from "@playwright/test";

/**
 * End-to-end tests against a running stack (`docker compose up`, seeded). They drive the real
 * storefront and admin: no route is stubbed and no payment is faked (an order paid in full by
 * gift card needs no payment provider). See docs/runbooks/local-development.md.
 */
export default defineConfig({
  testDir: "tests",
  // One shopper journey builds on the last (an admin issues the card the shopper pays with).
  fullyParallel: false,
  workers: 1,
  forbidOnly: true,
  retries: 0,
  timeout: 90_000,
  expect: { timeout: 15_000 },
  reporter: [["list"], ["html", { outputFolder: "report", open: "never" }]],
  use: {
    trace: "retain-on-failure",
    screenshot: "only-on-failure",
    ...devices["Desktop Chrome"],
  },
});
