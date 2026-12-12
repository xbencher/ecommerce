import "server-only";

import type { components } from "@repo/api-client";

import { currentOwner, ownerApi } from "@/lib/customization";

/**
 * The shopping bag (ADR 0014). It lives in the API, keyed to the signed-in customer or the
 * guest session cookie, and is re-priced there on every read: nothing about prices, discounts
 * or stock is ever taken from the browser.
 */

export type Bag = components["schemas"]["CartOut"];
export type BagLine = components["schemas"]["CartLineOut"];
export type Order = components["schemas"]["OrderOut"];

/** Items in the bag, for the header. 0 when there is no session yet or the API is down. */
export async function bagCount(): Promise<number> {
  const owner = await currentOwner(false);
  if (owner === null) return 0;
  const result = await ownerApi(owner)
    .GET("/cart/summary")
    .catch(() => undefined);
  return result?.data?.item_count ?? 0;
}

/** The priced bag, or null when there is no session yet (an empty bag). */
export async function getBag(): Promise<Bag | null> {
  const owner = await currentOwner(false);
  if (owner === null) return null;
  const result = await ownerApi(owner).GET("/cart");
  if (result.data === undefined) {
    throw new Error(`Cart API answered ${String(result.response.status)}`);
  }
  return result.data;
}

/** An order the visitor owns (their account's, or this guest session's), else null. */
export async function getOrder(orderId: string): Promise<Order | null> {
  const owner = await currentOwner(false);
  if (owner === null) return null;
  const result = await ownerApi(owner).GET("/checkout/orders/{order_id}", {
    params: { path: { order_id: orderId } },
  });
  if (result.response.status === 404) return null;
  if (result.data === undefined) {
    throw new Error(`Order API answered ${String(result.response.status)}`);
  }
  return result.data;
}
