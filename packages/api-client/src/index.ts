import createClient, { type Client, type ClientOptions } from "openapi-fetch";

import type { components, paths } from "./schema.ts";

export type { components, paths };
export type ApiClient = Client<paths>;

/**
 * Typed API client generated from the FastAPI OpenAPI schema.
 * `credentials: "include"` is the default so httpOnly session cookies are sent;
 * callers must pass an absolute base URL (validated by each app's env schema).
 */
export function createApiClient(
  baseUrl: URL,
  options: Omit<ClientOptions, "baseUrl"> = {},
): ApiClient {
  return createClient<paths>({ credentials: "include", ...options, baseUrl: baseUrl.origin });
}
