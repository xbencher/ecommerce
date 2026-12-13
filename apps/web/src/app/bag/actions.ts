"use server";

import { reach, verifyCsrfValue } from "@repo/auth";
import { refresh } from "next/cache";
import { z } from "zod";

import { refused, settle, STALE, type ActionResult } from "@/lib/action-result";
import { authConfig } from "@/lib/auth";
import type { Bag } from "@/lib/bag";
import { couponCode, giftCardCode } from "@/lib/bag-codes";
import { currentOwner, ownerApi } from "@/lib/customization";

/**
 * The bag's Server Actions. Inputs are checked for shape here and for meaning by the API,
 * which prices every line itself; the browser never sends an amount.
 */

const uuid = z.uuid();
const quantity = z.int().min(1).max(20);
const giftMessage = z.string().trim().max(300);

const addInput = z.object({ variantId: uuid, quantity });
const lineInput = z.object({ quantity, giftWrap: z.boolean(), giftMessage });
const UNREADABLE = "That could not be read. Reload the page and try again.";

function done(result: ActionResult<Bag>): ActionResult<Bag> {
  // Re-render the page the action came from: the header count and the bag itself.
  if (result.ok) refresh();
  return result;
}

/** Adds a ready-stock piece. Starts a guest session if there is none. */
export async function addToBag(csrf: string, input: unknown): Promise<ActionResult<Bag>> {
  if (!(await verifyCsrfValue(authConfig, csrf))) return refused(STALE);
  const parsed = addInput.safeParse(input);
  if (!parsed.success) return refused(UNREADABLE);
  const owner = await currentOwner(true);
  if (owner === null) return refused(STALE);
  const { variantId, quantity: count } = parsed.data;
  return done(
    settle(
      await reach(
        ownerApi(owner).POST("/cart/items", {
          body: { variant_id: variantId, quantity: count, gift_wrap: false },
        }),
      ),
    ),
  );
}

export async function changeLine(
  csrf: string,
  lineId: string,
  input: unknown,
): Promise<ActionResult<Bag>> {
  if (!(await verifyCsrfValue(authConfig, csrf))) return refused(STALE);
  const id = uuid.safeParse(lineId);
  const parsed = lineInput.safeParse(input);
  if (!id.success || !parsed.success) return refused(UNREADABLE);
  const owner = await currentOwner(false);
  if (owner === null) return refused(STALE);
  const { quantity: count, giftWrap, giftMessage: message } = parsed.data;
  return done(
    settle(
      await reach(
        ownerApi(owner).PUT("/cart/items/{item_id}", {
          params: { path: { item_id: id.data } },
          body: {
            quantity: count,
            gift_wrap: giftWrap,
            gift_message: giftWrap && message !== "" ? message : null,
          },
        }),
      ),
    ),
  );
}

export async function removeLine(csrf: string, lineId: string): Promise<ActionResult<Bag>> {
  if (!(await verifyCsrfValue(authConfig, csrf))) return refused(STALE);
  const id = uuid.safeParse(lineId);
  if (!id.success) return refused(UNREADABLE);
  const owner = await currentOwner(false);
  if (owner === null) return refused(STALE);
  return done(
    settle(
      await reach(
        ownerApi(owner).DELETE("/cart/items/{item_id}", {
          params: { path: { item_id: id.data } },
        }),
      ),
    ),
  );
}

/**
 * One field takes both kinds of code. One shaped like a gift card goes to the gift card first
 * (the API reads O, I and L as 0, 1 and 1); if no card has it, it is tried as an offer code.
 */
export async function applyCode(csrf: string, code: string): Promise<ActionResult<Bag>> {
  if (!(await verifyCsrfValue(authConfig, csrf))) return refused(STALE);
  const owner = await currentOwner(false);
  if (owner === null) return refused(STALE);
  const api = ownerApi(owner);
  const card = giftCardCode.safeParse(code);
  const coupon = couponCode.safeParse(code);
  if (card.success) {
    const result = settle(await reach(api.PUT("/cart/gift-card", { body: { code: card.data } })));
    if (result.ok || !coupon.success || result.code !== "gift_card_invalid") return done(result);
  }
  if (!coupon.success) return refused("This code is not valid.");
  return done(settle(await reach(api.PUT("/cart/coupon", { body: { code: coupon.data } }))));
}

export async function removeGiftCard(csrf: string): Promise<ActionResult<Bag>> {
  if (!(await verifyCsrfValue(authConfig, csrf))) return refused(STALE);
  const owner = await currentOwner(false);
  if (owner === null) return refused(STALE);
  return done(settle(await reach(ownerApi(owner).DELETE("/cart/gift-card"))));
}

export async function removeCoupon(csrf: string): Promise<ActionResult<Bag>> {
  if (!(await verifyCsrfValue(authConfig, csrf))) return refused(STALE);
  const owner = await currentOwner(false);
  if (owner === null) return refused(STALE);
  return done(settle(await reach(ownerApi(owner).DELETE("/cart/coupon"))));
}
