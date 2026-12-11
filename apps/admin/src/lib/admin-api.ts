import "server-only";

import type { ApiClient, components } from "@repo/api-client";
import { accessToken, requestContext, serverApi } from "@repo/auth";
import { forbidden, notFound, redirect } from "next/navigation";
import { cache } from "react";

import { authConfig } from "@/lib/auth";

export type Schemas = components["schemas"];
export type AdminProfile = Schemas["AdminProfile"];

/** An API client acting as the signed-in admin, or a redirect to sign-in. */
export async function adminApi(): Promise<ApiClient> {
  const token = await accessToken(authConfig);
  if (token === undefined) redirect("/login");
  return serverApi(authConfig, await requestContext(), token);
}

interface ApiResult<T> {
  readonly data?: T;
  readonly error?: unknown;
  readonly response: Response;
}

/**
 * The data of a read, or the matching page: sign-in for 401, the 403 page, the 404 page.
 * Anything else (API down, 5xx) throws to the route's error boundary.
 */
export async function must<T>(request: Promise<ApiResult<T>>): Promise<T> {
  const result = await request;
  if (result.data !== undefined) return result.data;
  const { status } = result.response;
  if (status === 401) redirect("/login");
  if (status === 403) forbidden();
  if (status === 404) notFound();
  throw new Error(`Admin API request failed with status ${String(status)}`);
}

/** The signed-in admin, fetched once per request however many components ask. */
export const adminProfile = cache(async (): Promise<AdminProfile> => {
  const api = await adminApi();
  return must(api.GET("/admin/auth/me"));
});

export function can(profile: AdminProfile, permission: string): boolean {
  return profile.permissions.includes(permission);
}

/** Pages call this first: without the permission, the 403 page instead of an API error. */
export async function requirePermission(permission: string): Promise<AdminProfile> {
  const profile = await adminProfile();
  if (!can(profile, permission)) forbidden();
  return profile;
}
