import "server-only";

import { accessToken, requestContext, serverApi } from "@repo/auth";
import type { components } from "@repo/api-client";
import { redirect } from "next/navigation";

import { authConfig } from "@/lib/auth";

export type AdminProfile = components["schemas"]["AdminProfile"];
export type AdminSession = components["schemas"]["SessionInfo"];

export interface AdminContext {
  readonly profile: AdminProfile;
  readonly sessions: readonly AdminSession[];
}

/** The signed-in admin with their sessions, or a redirect to sign-in. */
export async function currentAdmin(): Promise<AdminContext> {
  const token = await accessToken(authConfig);
  if (token === undefined) redirect("/login");
  const api = serverApi(authConfig, await requestContext(), token);
  const [me, sessions] = await Promise.all([
    api.GET("/admin/auth/me"),
    api.GET("/admin/auth/sessions"),
  ]);
  if (me.data === undefined || sessions.data === undefined) redirect("/login");
  return { profile: me.data, sessions: sessions.data };
}
