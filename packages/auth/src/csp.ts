/**
 * Content-Security-Policy for the two Next apps (ADR 0019).
 *
 * - The admin passes a per-request nonce: scripts run only if they carry it ('strict-dynamic'
 *   lets those scripts load their own dependencies, such as Turnstile).
 * - The storefront passes `nonce: null`: Partial Prerendering serves static shells whose inline
 *   bootstrap scripts cannot carry a per-request nonce, so inline scripts are allowed and the
 *   framework's script files are pinned by Subresource Integrity instead. Every other directive
 *   is as strict as the admin's.
 *
 * Style sheets come from this site only (plus the nonce on the admin). Inline `style`
 * attributes are allowed through `style-src-attr`: next/image, colour swatches and rating bars
 * set them, and an attribute cannot load anything or run script.
 */

export interface CspOptions {
  /** A fresh nonce for this response, or null for the inline-script policy (storefront). */
  readonly nonce: string | null;
  /** `next dev` needs eval (React refresh) and a websocket for hot reload. */
  readonly development: boolean;
  /** Served over https: ask browsers to upgrade any stray http subresource. */
  readonly secureTransport: boolean;
  readonly scriptOrigins?: readonly string[];
  readonly connectOrigins?: readonly string[];
  readonly frameOrigins?: readonly string[];
  readonly imageOrigins?: readonly string[];
}

/** A third party, by the origins each directive must allow for it. */
export interface CspSources {
  readonly scripts: readonly string[];
  readonly frames: readonly string[];
  readonly connect: readonly string[];
  readonly images: readonly string[];
}

/** Cloudflare Turnstile: the challenge script and its iframe. */
export const TURNSTILE: CspSources = {
  scripts: ["https://challenges.cloudflare.com"],
  frames: ["https://challenges.cloudflare.com"],
  connect: [],
  images: [],
};

/** Razorpay Checkout: script, payment frames, its telemetry calls and bank/method logos. */
export const RAZORPAY: CspSources = {
  scripts: ["https://checkout.razorpay.com"],
  frames: ["https://api.razorpay.com", "https://checkout.razorpay.com"],
  connect: ["https://api.razorpay.com", "https://lumberjack.razorpay.com"],
  images: ["https://cdn.razorpay.com"],
};

const NONCE = /^[A-Za-z0-9+/]{22}==$/;

/** A 128-bit, base64 nonce from the platform CSPRNG. */
export function newNonce(): string {
  const bytes = crypto.getRandomValues(new Uint8Array(16));
  return btoa(String.fromCharCode(...bytes));
}

/**
 * The scheme, host and port of an http(s) URL, as a CSP source. Throws on anything else, so a
 * misconfigured origin stops the app at boot instead of widening the policy.
 */
export function cspOrigin(url: string): string {
  const parsed = new URL(url);
  if (parsed.protocol !== "https:" && parsed.protocol !== "http:") {
    throw new Error(`CSP origin must be http(s): ${url}`);
  }
  return parsed.origin;
}

function unique(values: readonly string[]): string[] {
  return [...new Set(values)];
}

export function contentSecurityPolicy(options: CspOptions): string {
  const { nonce, development } = options;
  if (nonce !== null && !NONCE.test(nonce)) throw new Error("CSP nonce must come from newNonce()");
  const scripts = [
    "'self'",
    ...(nonce === null ? ["'unsafe-inline'"] : [`'nonce-${nonce}'`, "'strict-dynamic'"]),
    ...(options.scriptOrigins ?? []),
    ...(development ? ["'unsafe-eval'"] : []),
  ];
  // `next dev` injects <style> elements for hot reload; production pages have none.
  const styles = [
    "'self'",
    ...(nonce === null ? [] : [`'nonce-${nonce}'`]),
    ...(development ? ["'unsafe-inline'"] : []),
  ];
  const connect = ["'self'", ...(options.connectOrigins ?? []), ...(development ? ["ws:"] : [])];
  const frames = options.frameOrigins ?? [];
  const directives: (readonly [string, readonly string[]])[] = [
    ["default-src", ["'self'"]],
    ["script-src", unique(scripts)],
    ["style-src", unique(styles)],
    ["style-src-attr", ["'unsafe-inline'"]],
    ["img-src", unique(["'self'", "data:", "blob:", ...(options.imageOrigins ?? [])])],
    ["font-src", ["'self'"]],
    ["connect-src", unique(connect)],
    ["frame-src", frames.length === 0 ? ["'none'"] : unique(frames)],
    ["worker-src", ["'self'"]],
    ["manifest-src", ["'self'"]],
    ["media-src", ["'self'"]],
    ["object-src", ["'none'"]],
    ["base-uri", ["'none'"]],
    ["form-action", ["'self'"]],
    ["frame-ancestors", ["'none'"]],
  ];
  if (options.secureTransport) directives.push(["upgrade-insecure-requests", []]);
  return directives
    .map(([name, sources]) => (sources.length === 0 ? name : `${name} ${sources.join(" ")}`))
    .join("; ");
}
