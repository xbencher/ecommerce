import "server-only";

import type { ApiClient, components } from "@repo/api-client";
import { cookieOptions, isSecure, requestContext, serverApi } from "@repo/auth";
import { cookies } from "next/headers";

import { authConfig } from "@/lib/auth";
import { currentOwner } from "@/lib/customization";

/**
 * The order page's access (ADR 0016). The owner (account or guest session) always sees their
 * order. Anyone else needs the signed link from an order email: /orders/link/<token> checks it
 * with the API and keeps it in an httpOnly cookie scoped to that one order's path, which this
 * module forwards to the API as `X-Order-Access`. The token never reaches client code.
 */

export type OrderPage = components["schemas"]["CustomerOrderOut"];

export const ORDER_ID = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/;
export const LINK_TOKEN = /^[A-Za-z0-9_-]{20,64}$/;
const ACCESS_HEADER = "X-Order-Access";
// The link itself lasts 30 days; the cookie never outlives it.
const LINK_MAX_AGE_SECONDS = 30 * 24 * 60 * 60;

function linkCookie(): string {
  return `${isSecure(authConfig.appUrl) ? "__Secure-" : ""}c_order`;
}

export function orderPath(orderId: string): string {
  return `/orders/${orderId}`;
}

/** Remembers an email link for its order (route handlers and Server Actions only). */
export async function keepOrderLink(orderId: string, token: string): Promise<void> {
  const store = await cookies();
  store.set(linkCookie(), token, {
    ...cookieOptions(authConfig.appUrl, LINK_MAX_AGE_SECONDS),
    // Sent only with requests for this order's pages and actions.
    path: orderPath(orderId),
    sameSite: "lax",
  });
}

/** An API client acting for whoever is looking at `orderId`, or null if they cannot. */
export async function orderViewerApi(orderId: string): Promise<ApiClient | null> {
  if (!ORDER_ID.test(orderId)) return null;
  const owner = await currentOwner(false);
  const link = (await cookies()).get(linkCookie())?.value;
  const headers: Record<string, string> = { ...owner?.headers };
  if (link !== undefined && LINK_TOKEN.test(link)) headers[ACCESS_HEADER] = link;
  if (Object.keys(headers).length === 0) return null;
  return serverApi(authConfig, owner?.context ?? (await requestContext()), undefined, headers);
}

/** The order page's data, or null when this visitor may not see it (or it does not exist). */
export async function getOrderPage(orderId: string): Promise<OrderPage | null> {
  const api = await orderViewerApi(orderId);
  if (api === null) return null;
  const result = await api.GET("/orders/{order_id}", {
    params: { path: { order_id: orderId } },
  });
  if (result.response.status === 404 || result.response.status === 401) return null;
  if (result.data === undefined) {
    throw new Error(`Order API answered ${String(result.response.status)}`);
  }
  return result.data;
}
