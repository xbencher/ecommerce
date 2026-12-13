import { expect, test, type BrowserContext, type Page } from "@playwright/test";

import { ADMIN, bootstrapAdmin, passTurnstile, STOREFRONT, totpCode } from "./support.ts";

/**
 * The store's main journey, end to end and in order: an admin signs in and issues a gift card;
 * a shopper personalises a piece and pays for it with that card; the admin finds the order and
 * its design waiting for the atelier.
 */
test.describe.configure({ mode: "serial" });

const PRODUCT = "/bandanas/atelier-monogram-bandana";
const MONOGRAM = "AK";

let staff: BrowserContext;
let admin: Page;
let giftCardCode = "";
let orderPath = "";

test.beforeAll(async ({ browser }) => {
  staff = await browser.newContext({ baseURL: ADMIN });
  admin = await staff.newPage();
});

test.afterAll(async () => {
  await staff.close();
});

test("an admin signs in, sets up two-factor and issues a gift card", async () => {
  const account = bootstrapAdmin();
  await admin.goto("/login");
  await admin.getByLabel("Email").fill(account.email);
  await admin.getByLabel("Password").fill(account.password);
  await passTurnstile(admin);
  await admin.getByRole("button", { name: "Continue" }).click();

  // First sign-in: the account must enrol an authenticator before it can do anything.
  await expect(admin).toHaveURL(/\/login\/setup-two-factor/);
  await admin.getByRole("button", { name: "Show QR code" }).click();
  const secret = (await admin.locator("code").first().textContent())?.trim() ?? "";
  expect(secret).toMatch(/^[A-Z2-7]{16,}$/);
  await admin.getByLabel("6-digit code").fill(totpCode(secret));
  await admin.getByRole("button", { name: "Confirm and sign in" }).click();
  await expect(admin).not.toHaveURL(/\/login/);

  await admin.goto("/marketing/gift-cards");
  await admin.getByLabel("Amount (₹)").fill("50000");
  await admin.getByLabel("Why it was issued (staff only)").fill("End-to-end test purchase");
  await admin.getByRole("button", { name: "Issue gift card" }).click();
  const notice = admin.getByText(/Gift card issued\. Its code is/);
  await expect(notice).toBeVisible();
  const match = /Its code is ([A-Z0-9-]+)\./.exec((await notice.textContent()) ?? "");
  giftCardCode = match?.[1] ?? "";
  expect(giftCardCode.replaceAll("-", "")).toHaveLength(16);
});

test("a shopper personalises a piece and pays for it with the gift card", async ({ page }) => {
  expect(giftCardCode).not.toBe("");
  await page.goto(`${STOREFRONT}${PRODUCT}/customize`);

  // Walk the steps in order. Colour and material are required, so the first of each is picked;
  // the monogram goes in on the lettering step. Each Next is retried until the heading moves on,
  // because a click that lands before hydration does nothing.
  const heading = page.locator("#step-heading");
  const advanceTo = async (label: string): Promise<void> => {
    await expect(async () => {
      await page.getByRole("button", { name: `Next: ${label}` }).click({ timeout: 2_000 });
      await expect(heading).toHaveText(label, { timeout: 2_000 });
    }).toPass();
  };
  await advanceTo("Colour");
  await page.getByRole("radio").first().check();
  await advanceTo("Material");
  await page.getByRole("radio").first().check();
  await advanceTo("Your image");
  await advanceTo("Lettering");
  await page.getByLabel("Monogram").fill(MONOGRAM);
  await advanceTo("Review");
  await expect(page.getByRole("heading", { name: "Review" })).toBeVisible();
  await page.getByRole("button", { name: "Add to bag" }).click();
  await expect(page).toHaveURL(/\/bag/);

  const pieces = page.getByRole("region", { name: "Pieces in your bag" });
  // The bag names the personalisation; the letters themselves are on the proof and order.
  await expect(pieces).toContainText("Monogram");
  await page.getByLabel("Gift card or offer code").fill(giftCardCode);
  await page.getByRole("button", { name: "Apply" }).click();
  await expect(page.getByText(/Gift card \(…/)).toBeVisible();

  await page.getByRole("link", { name: /checkout/i }).click();
  await expect(page).toHaveURL(/\/checkout/);
  await page.getByLabel("Email").fill(`e2e-shopper-${String(Date.now())}@example.com`);
  await page.getByLabel("Mobile number").fill("9876543210");
  await page.getByLabel("Full name").fill("Asha Kapoor");
  await page.getByLabel("Address", { exact: true }).fill("12 Linking Road");
  await page.getByLabel("City").fill("Mumbai");
  await page.getByLabel("PIN code").fill("400050");
  await page.getByLabel("State").selectOption({ label: "Maharashtra" });
  await passTurnstile(page);
  // The card covers everything: nothing is left to pay, so there is no payment step.
  await page.getByRole("button", { name: "Place order" }).click();

  await expect(page).toHaveURL(/\/orders\//);
  orderPath = new URL(page.url()).pathname;
  await expect(page.getByText("Order confirmed").first()).toBeVisible();
});

test("the admin finds the paid order and its design waiting for review", async () => {
  const orderId = orderPath.split("/").at(-1) ?? "";
  expect(orderId).toMatch(/^[0-9a-f-]{36}$/);
  await admin.goto(`/orders/${orderId}`);
  await expect(admin.getByRole("heading", { name: /^Order #\d+/ })).toBeVisible();
  await expect(admin.getByText("Design review", { exact: true })).toBeVisible();
  const pieces = admin.getByRole("region", { name: "Pieces" });
  await expect(pieces).toContainText("Monogram");
  // The letters themselves are on the design the atelier reviews.
  const designs = admin.getByRole("region", { name: "Designs" });
  await designs.getByRole("link", { name: "Atelier Monogram Bandana" }).click();
  await expect(admin).toHaveURL(/\/designs\//);
  await expect(admin.getByText(MONOGRAM).first()).toBeVisible();
});
