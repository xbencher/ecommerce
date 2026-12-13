"use server";

import type { components } from "@repo/api-client";
import { reach, verifyCsrfValue } from "@repo/auth";
import { z } from "zod";

import { refused, settle, STALE, type ActionResult } from "@/lib/action-result";
import { authConfig } from "@/lib/auth";
import { currentOwner, ownerApi } from "@/lib/customization";

/**
 * Checkout's Server Actions (ADR 0014). The order is priced and written by the API; the
 * browser only says what it saw (`expectedTotalMinor`) so a price change is never charged
 * silently. Payment is confirmed from Razorpay's records, not from the browser's word.
 */

export type Quote = components["schemas"]["CheckoutQuoteOut"];
export type Placed = components["schemas"]["CheckoutOut"];
export type PaymentSession = components["schemas"]["PaymentSessionOut"];

const uuid = z.uuid();
const stateCode = z.string().regex(/^[0-9]{2}$/);
const line = z.string().trim().min(1).max(200);
const optionalLine = z
  .string()
  .trim()
  .max(200)
  .transform((value) => (value === "" ? null : value));

const address = z.object({
  full_name: z.string().trim().min(1).max(120),
  phone: z
    .string()
    .trim()
    .regex(/^(\+91)?[6-9][0-9]{9}$/),
  line1: line,
  line2: optionalLine,
  landmark: optionalLine,
  city: z.string().trim().min(1).max(100),
  state_code: stateCode,
  postal_code: z
    .string()
    .trim()
    .regex(/^[1-9][0-9]{5}$/),
});

const checkoutInput = z.object({
  email: z.email().max(254),
  shippingAddress: address,
  expectedTotalMinor: z.int().min(0),
  // What is left after any gift card: the shopper agreed to pay this through Razorpay.
  expectedAmountDueMinor: z.int().min(0),
  turnstileToken: z.string().min(1).max(2048),
});
const idempotencyKey = z.string().regex(/^[A-Za-z0-9_-]{16,64}$/);
const confirmation = z.object({
  razorpay_order_id: z.string().regex(/^order_[A-Za-z0-9]{8,30}$/),
  razorpay_payment_id: z.string().regex(/^pay_[A-Za-z0-9]{8,30}$/),
  razorpay_signature: z.string().regex(/^[0-9a-f]{64}$/),
});

/** The bag priced for a delivery state: the GST split (CGST + SGST, or IGST) depends on it. */
export async function quoteCheckout(csrf: string, state: string): Promise<ActionResult<Quote>> {
  if (!(await verifyCsrfValue(authConfig, csrf))) return refused(STALE);
  const parsed = stateCode.safeParse(state);
  if (!parsed.success) return refused("Choose a state.");
  const owner = await currentOwner(false);
  if (owner === null) return refused(STALE);
  return settle(
    await reach(ownerApi(owner).POST("/checkout/quote", { body: { state_code: parsed.data } })),
  );
}

/**
 * Places the order and opens its payment. `key` is kept by the browser for this attempt, so a
 * retried or doubled submit returns the same order instead of a second one.
 */
export async function placeOrder(
  csrf: string,
  key: string,
  input: unknown,
): Promise<ActionResult<Placed>> {
  if (!(await verifyCsrfValue(authConfig, csrf))) return refused(STALE);
  const parsedKey = idempotencyKey.safeParse(key);
  const parsed = checkoutInput.safeParse(input);
  if (!parsedKey.success || !parsed.success) {
    return refused("Please check your details and complete the security check.");
  }
  const owner = await currentOwner(false);
  if (owner === null) return refused(STALE);
  const { email, shippingAddress, expectedTotalMinor, expectedAmountDueMinor, turnstileToken } =
    parsed.data;
  return settle(
    await reach(
      ownerApi(owner).POST("/checkout", {
        params: { header: { "Idempotency-Key": parsedKey.data } },
        body: {
          email,
          shipping_address: { ...shippingAddress, country_code: "IN" },
          expected_total_minor: expectedTotalMinor,
          expected_amount_due_minor: expectedAmountDueMinor,
          turnstile_token: turnstileToken,
        },
      }),
    ),
  );
}

/** A fresh payment for an unpaid order (after a failed or abandoned attempt). */
export async function reopenPayment(csrf: string, orderId: string): Promise<ActionResult<Placed>> {
  if (!(await verifyCsrfValue(authConfig, csrf))) return refused(STALE);
  const id = uuid.safeParse(orderId);
  if (!id.success) return refused(STALE);
  const owner = await currentOwner(false);
  if (owner === null) return refused(STALE);
  return settle(
    await reach(
      ownerApi(owner).POST("/checkout/orders/{order_id}/payment", {
        params: { path: { order_id: id.data } },
      }),
    ),
  );
}

/**
 * Razorpay Checkout's success callback. The API checks the signature and then reads the
 * payment back from Razorpay before marking anything paid; the webhook does the same if this
 * call never arrives.
 */
export async function confirmPayment(
  csrf: string,
  orderId: string,
  response: unknown,
): Promise<ActionResult<null>> {
  if (!(await verifyCsrfValue(authConfig, csrf))) return refused(STALE);
  const id = uuid.safeParse(orderId);
  const parsed = confirmation.safeParse(response);
  if (!id.success || !parsed.success) return refused("This payment could not be read.");
  const owner = await currentOwner(false);
  if (owner === null) return refused(STALE);
  const result = await reach(
    ownerApi(owner).POST("/checkout/orders/{order_id}/confirm", {
      params: { path: { order_id: id.data } },
      body: {
        provider_order_id: parsed.data.razorpay_order_id,
        provider_payment_id: parsed.data.razorpay_payment_id,
        signature: parsed.data.razorpay_signature,
      },
    }),
  );
  const settled = settle(result);
  return settled.ok ? { ok: true, data: null } : settled;
}
