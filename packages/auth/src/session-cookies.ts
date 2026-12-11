import type { components } from "@repo/api-client";

import {
  ACCESS_COOKIE_SKEW_SECONDS,
  cookieNames,
  cookieOptions,
  secondsUntil,
  type AuthConfig,
} from "./config.ts";

export type SessionTokens = components["schemas"]["SessionTokens"];

interface CookieWriter {
  set(name: string, value: string, options: ReturnType<typeof cookieOptions>): unknown;
  delete(name: string): unknown;
}

export function writeTokens(store: CookieWriter, config: AuthConfig, tokens: SessionTokens): void {
  const names = cookieNames(config);
  const accessAge = secondsUntil(tokens.access_expires_at) - ACCESS_COOKIE_SKEW_SECONDS;
  store.set(names.access, tokens.access_token, cookieOptions(config.appUrl, accessAge));
  store.set(
    names.refresh,
    tokens.refresh_token,
    cookieOptions(config.appUrl, secondsUntil(tokens.refresh_expires_at)),
  );
  store.delete(names.pending);
}

export function clearTokens(store: CookieWriter, config: AuthConfig): void {
  const names = cookieNames(config);
  store.delete(names.access);
  store.delete(names.refresh);
  store.delete(names.pending);
}
