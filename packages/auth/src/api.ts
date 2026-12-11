import { createApiClient, type ApiClient } from "@repo/api-client";

import { forwardedHeaders, type ClientContext } from "./client-context.ts";
import type { AuthConfig } from "./config.ts";

/**
 * Server-to-server client: forwards the end user's context and, when given, the token and any
 * extra headers (e.g. the storefront's guest-session header).
 */
export function serverApi(
  config: AuthConfig,
  context: ClientContext,
  accessToken?: string,
  extraHeaders: Readonly<Record<string, string>> = {},
): ApiClient {
  const headers = { ...forwardedHeaders(context), ...extraHeaders };
  if (accessToken !== undefined) headers["Authorization"] = `Bearer ${accessToken}`;
  return createApiClient(config.apiUrl, { headers, cache: "no-store", redirect: "error" });
}
