import { contentSecurityPolicy, cspOrigin, RAZORPAY, TURNSTILE } from "@repo/auth/csp";

import type { BrowserOrigins, ServerEnv } from "../env-schema.ts";

/** Pages that open Razorpay Checkout; only these may load and frame it. */
const PAYMENT_PAGES = /^\/(checkout|orders\/[^/]+)\/?$/;

/**
 * The storefront's Content-Security-Policy for one page (ADR 0019): no nonce, because Partial
 * Prerendering serves static shells; everything else locked to this site, Turnstile, the media
 * hosts, and Razorpay on the payment pages only.
 */
export function storefrontCsp(pathname: string, env: ServerEnv, origins: BrowserOrigins): string {
  const payment = PAYMENT_PAGES.test(pathname);
  return contentSecurityPolicy({
    nonce: null,
    development: env.NODE_ENV === "development",
    secureTransport: env.SITE_URL.startsWith("https://"),
    scriptOrigins: [...TURNSTILE.scripts, ...(payment ? RAZORPAY.scripts : [])],
    frameOrigins: [...TURNSTILE.frames, ...(payment ? RAZORPAY.frames : [])],
    connectOrigins: payment ? RAZORPAY.connect : [],
    imageOrigins: [
      cspOrigin(origins.MEDIA_PUBLIC_BASE_URL),
      cspOrigin(origins.S3_PRESIGN_ENDPOINT_URL),
      ...(payment ? RAZORPAY.images : []),
    ],
  });
}
