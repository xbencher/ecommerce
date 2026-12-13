import "server-only";

import { accessToken, requestContext, serverApi } from "@repo/auth";
import type { components } from "@repo/api-client";
import { redirect } from "next/navigation";

import { authConfig } from "@/lib/auth";

export type CustomerProfile = components["schemas"]["UserProfile"];

/**
 * The signed-in customer, or a redirect to sign-in that comes back to `returnTo`.
 * The API is the authority, not the cookie.
 */
export async function currentCustomer(returnTo = "/account"): Promise<CustomerProfile> {
  const token = await accessToken(authConfig);
  if (token === undefined) redirect(`/account/login?next=${encodeURIComponent(returnTo)}`);
  const result = await serverApi(authConfig, await requestContext(), token).GET("/auth/me");
  if (result.data === undefined) redirect(`/account/login?next=${encodeURIComponent(returnTo)}`);
  return result.data;
}
