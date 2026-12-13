import "server-only";

import type { components } from "@repo/api-client";
import { accessToken, requestContext, serverApi } from "@repo/auth";
import { redirect } from "next/navigation";

import { authConfig } from "@/lib/auth";

/**
 * The signed-in customer's own data (ADR 0018). Never cached: every read goes to the API as
 * the customer, and the API decides what is theirs.
 */

type Schemas = components["schemas"];
export type OrderHistory = Schemas["OrderHistory"];
export type OrderSummary = Schemas["OrderSummary"];
export type SavedAddress = Schemas["SavedAddress"];
export type Wishlist = Schemas["Wishlist"];
export type ReviewOverview = Schemas["ReviewOverview"];
export type MyReview = Schemas["MyReview"];
export type CustomerApi = ReturnType<typeof serverApi>;

interface Outcome<T> {
  readonly data?: T;
  readonly response: Response;
}

function signIn(returnTo: string): never {
  redirect(`/account/login?next=${encodeURIComponent(returnTo)}`);
}

/** The API as the signed-in customer, or a redirect to sign in and come back to `returnTo`. */
export async function customerApi(returnTo: string): Promise<CustomerApi> {
  const token = await accessToken(authConfig);
  if (token === undefined) signIn(returnTo);
  return serverApi(authConfig, await requestContext(), token);
}

/** For Server Actions and optional page parts: null when nobody is signed in. */
export async function customerApiOrNull(): Promise<CustomerApi | null> {
  const token = await accessToken(authConfig);
  if (token === undefined) return null;
  return serverApi(authConfig, await requestContext(), token);
}

/** A page's data. An expired session goes to sign-in; any other failure is an error page. */
export async function load<T>(returnTo: string, request: Promise<Outcome<T>>): Promise<T> {
  const { data, response } = await request;
  if (response.status === 401) signIn(returnTo);
  if (data === undefined) throw new Error(`Account API answered ${String(response.status)}`);
  return data;
}
