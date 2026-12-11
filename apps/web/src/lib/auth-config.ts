import type { AuthConfig } from "@repo/auth";

import type { ServerEnv } from "../env-schema.ts";

/** Storefront sessions: customer realm, cookies scoped to the site origin. */
export function storefrontAuth(env: ServerEnv): AuthConfig {
  return {
    realm: "customer",
    appUrl: new URL(env.SITE_URL),
    apiUrl: new URL(env.API_INTERNAL_URL),
  };
}
