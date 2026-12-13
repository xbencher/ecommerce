import { contentSecurityPolicy, cspOrigin, newNonce, TURNSTILE } from "@repo/auth/csp";

import type { BrowserOrigins, ServerEnv } from "../env-schema.ts";

/**
 * The admin's Content-Security-Policy (ADR 0019): a fresh nonce per response with
 * 'strict-dynamic', so only scripts Next rendered for this request run. Every admin page is
 * rendered per request (app/layout.tsx), so every page can carry the nonce.
 */
export function adminCsp(
  env: ServerEnv,
  origins: BrowserOrigins,
): { readonly nonce: string; readonly policy: string } {
  const nonce = newNonce();
  const policy = contentSecurityPolicy({
    nonce,
    development: env.NODE_ENV === "development",
    secureTransport: env.ADMIN_URL.startsWith("https://"),
    scriptOrigins: TURNSTILE.scripts,
    frameOrigins: TURNSTILE.frames,
    imageOrigins: [
      cspOrigin(origins.MEDIA_PUBLIC_BASE_URL),
      cspOrigin(origins.S3_PRESIGN_ENDPOINT_URL),
    ],
  });
  return { nonce, policy };
}
