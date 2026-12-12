import { requestContext, serverApi } from "@repo/auth";
import { type NextRequest, NextResponse } from "next/server";

import { env } from "@/env";
import { authConfig } from "@/lib/auth";
import { keepOrderLink, LINK_TOKEN, orderPath } from "@/lib/orders";

/**
 * The link in an order email. The API checks the token; if it is good, the token is kept in an
 * httpOnly cookie for that order's pages only and the visitor lands on the order, with the
 * token gone from the address bar (and from any Referer sent later).
 */

function away(path: string): NextResponse {
  const response = NextResponse.redirect(new URL(path, env.SITE_URL), 303);
  response.headers.set("Referrer-Policy", "no-referrer");
  response.headers.set("Cache-Control", "private, no-store");
  return response;
}

export async function GET(
  _request: NextRequest,
  context: RouteContext<"/orders/link/[token]">,
): Promise<NextResponse> {
  const { token } = await context.params;
  if (!LINK_TOKEN.test(token)) return away("/orders/link-expired");
  const result = await serverApi(authConfig, await requestContext())
    .POST("/orders/link", { body: { token } })
    .catch(() => undefined);
  const orderId = result?.data?.order_id;
  if (orderId === undefined) return away("/orders/link-expired");
  await keepOrderLink(orderId, token);
  return away(orderPath(orderId));
}
