import { createApiClient, type ApiClient } from "@repo/api-client";

import { forwardedHeaders, type ClientContext } from "./client-context.ts";
import type { AuthConfig } from "./config.ts";

/** Server-to-server client: forwards the end user's context and, when given, the token. */
export function serverApi(
  config: AuthConfig,
  context: ClientContext,
  accessToken?: string,
): ApiClient {
  const headers = forwardedHeaders(context);
  if (accessToken !== undefined) headers["Authorization"] = `Bearer ${accessToken}`;
  return createApiClient(config.apiUrl, { headers, cache: "no-store", redirect: "error" });
}
