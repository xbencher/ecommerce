import "server-only";

import { randomBytes } from "node:crypto";

import type { ApiClient } from "@repo/api-client";
import { createApiClient } from "@repo/api-client";
import {
  accessToken,
  cookieOptions,
  requestContext,
  serverApi,
  type ClientContext,
} from "@repo/auth";
import { cacheLife, cacheTag } from "next/cache";
import { cookies } from "next/headers";

import { env } from "@/env";
import { authConfig } from "@/lib/auth";
import type { Customizer } from "@/lib/design";
import { guestCookieName } from "@/lib/guest-cookie";

/**
 * The storefront side of customisation (ADR 0013). Shoppers can design before signing in: the
 * browser then holds a random guest session in an httpOnly cookie, which this server forwards
 * to the API as `X-Guest-Token` (the API stores only its hash). After sign-in the guest's
 * uploads and designs move to the account and the cookie is dropped.
 */

export const GUEST_HEADER = "X-Guest-Token";
const GUEST_MAX_AGE_SECONDS = 30 * 24 * 60 * 60;
const GUEST_TOKEN = /^[A-Za-z0-9_-]{43}$/;

function guestCookie(): string {
  return guestCookieName(authConfig.appUrl);
}

/** The customizer's data for a product: public and cached like the product page. */
export async function getCustomizer(
  productId: string,
  categorySlug: string,
  slug: string,
): Promise<Customizer | null> {
  "use cache";
  cacheLife("catalog");
  // Tagged with the product even when it is not customisable yet: enabling it in the admin
  // revalidates `product:<id>`, so the storefront notices within seconds.
  cacheTag("catalog", `product:${productId}`);
  const result = await createApiClient(new URL(env.API_INTERNAL_URL), {
    redirect: "error",
  }).GET("/customization/products/{category_slug}/{slug}", {
    params: { path: { category_slug: categorySlug, slug } },
  });
  if (result.response.status === 404) return null;
  if (result.data === undefined) {
    throw new Error(`Customization API answered ${String(result.response.status)}`);
  }
  return result.data;
}

export interface Owner {
  readonly headers: Readonly<Record<string, string>>;
  readonly signedIn: boolean;
  readonly context: ClientContext;
}

/**
 * Who is customising: the signed-in customer, else the guest session. With `create`, a guest
 * session is started if there is none (only from Server Actions and route handlers, which may
 * set cookies). Null when there is neither and none may be created.
 */
export async function currentOwner(create: boolean): Promise<Owner | null> {
  const context = await requestContext();
  const token = await accessToken(authConfig);
  if (token !== undefined) {
    return { headers: { Authorization: `Bearer ${token}` }, signedIn: true, context };
  }
  const store = await cookies();
  let guest = store.get(guestCookie())?.value;
  if (guest === undefined || !GUEST_TOKEN.test(guest)) {
    if (!create) return null;
    guest = randomBytes(32).toString("base64url");
    store.set(guestCookie(), guest, cookieOptions(authConfig.appUrl, GUEST_MAX_AGE_SECONDS));
  }
  return { headers: { [GUEST_HEADER]: guest }, signedIn: false, context };
}

export function ownerApi(owner: Owner): ApiClient {
  return serverApi(authConfig, owner.context, undefined, owner.headers);
}

/** Right after sign-in: move the guest session's uploads and designs to the account. */
export async function claimGuestWork(accessTokenValue: string): Promise<void> {
  const store = await cookies();
  const guest = store.get(guestCookie())?.value;
  if (guest === undefined) return;
  if (!GUEST_TOKEN.test(guest)) {
    store.delete(guestCookie());
    return;
  }
  // Best effort: on failure the cookie stays, so the next sign-in tries again and the guest's
  // work is never stranded.
  const result = await serverApi(authConfig, await requestContext(), accessTokenValue, {
    [GUEST_HEADER]: guest,
  })
    .POST("/customization/claim")
    .catch(() => undefined);
  if (result?.data !== undefined) store.delete(guestCookie());
}
