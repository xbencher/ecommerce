import type { AuthConfig } from "@repo/auth";

import type { ServerEnv } from "../env-schema.ts";

/** Admin sessions: admin realm, cookies scoped to the admin origin. */
export function adminAuth(env: ServerEnv): AuthConfig {
  return { realm: "admin", appUrl: new URL(env.ADMIN_URL), apiUrl: new URL(env.API_INTERNAL_URL) };
}
