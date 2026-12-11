import "server-only";

import { cookies, headers } from "next/headers";

import { serverApi } from "./api.ts";
import { clientContextFrom, type ClientContext } from "./client-context.ts";
import { cookieNames, cookieOptions, type AuthConfig } from "./config.ts";
import { clearTokens, writeTokens, type SessionTokens } from "./session-cookies.ts";

export type { SessionTokens };

/** Five minutes, matching the API's pending-login lifetime. */
const PENDING_MAX_AGE_SECONDS = 300;

export async function requestContext(): Promise<ClientContext> {
  return clientContextFrom(await headers());
}
/** Call from Server Actions only: Server Components cannot write cookies. */
export async function startSession(config: AuthConfig, tokens: SessionTokens): Promise<void> {
  writeTokens(await cookies(), config, tokens);
}

export async function setPendingLogin(config: AuthConfig, pendingToken: string): Promise<void> {
  const store = await cookies();
  store.set(
    cookieNames(config).pending,
    pendingToken,
    cookieOptions(config.appUrl, PENDING_MAX_AGE_SECONDS),
  );
}

export async function pendingLogin(config: AuthConfig): Promise<string | undefined> {
  return (await cookies()).get(cookieNames(config).pending)?.value;
}

export async function accessToken(config: AuthConfig): Promise<string | undefined> {
  return (await cookies()).get(cookieNames(config).access)?.value;
}

/** Revoke the session server-side, then drop the cookies; safe to call when signed out. */
export async function endSession(config: AuthConfig): Promise<void> {
  const store = await cookies();
  const refreshToken = store.get(cookieNames(config).refresh)?.value;
  if (refreshToken !== undefined) {
    const api = serverApi(config, await requestContext());
    const body = { refresh_token: refreshToken };
    await (config.realm === "admin"
      ? api.POST("/admin/auth/logout", { body })
      : api.POST("/auth/logout", { body }));
  }
  clearTokens(store, config);
}
