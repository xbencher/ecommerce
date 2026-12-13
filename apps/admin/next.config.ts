import path from "node:path";

import type { NextConfig } from "next";

const isProduction = process.env.NODE_ENV === "production";

// Headers for every response. The nonce Content-Security-Policy is written per request by
// src/proxy.ts.
const securityHeaders = [
  { key: "X-Content-Type-Options", value: "nosniff" },
  { key: "X-Robots-Tag", value: "noindex, nofollow, noarchive" },
  { key: "Referrer-Policy", value: "no-referrer" },
  { key: "X-Frame-Options", value: "DENY" },
  { key: "Cross-Origin-Opener-Policy", value: "same-origin" },
  { key: "Cross-Origin-Resource-Policy", value: "same-origin" },
  { key: "Cross-Origin-Embedder-Policy", value: "credentialless" },
  { key: "Permissions-Policy", value: "camera=(), microphone=(), geolocation=(), payment=()" },
  ...(isProduction
    ? [{ key: "Strict-Transport-Security", value: "max-age=63072000; includeSubDomains; preload" }]
    : []),
];

const config: NextConfig = {
  output: "standalone",
  outputFileTracingRoot: path.join(import.meta.dirname, "../.."),
  poweredByHeader: false,
  reactStrictMode: true,
  typedRoutes: true,
  // src/proxy.ts redirects `/x/` to `/x` itself, with a Content-Type (ZAP 10019).
  skipTrailingSlashRedirect: true,
  transpilePackages: ["@repo/api-client", "@repo/auth", "@repo/ui"],
  images: { formats: ["image/avif", "image/webp"] },
  experimental: {
    // forbidden() renders app/forbidden.tsx when a page needs a permission the admin lacks.
    authInterrupts: true,
    // Image uploads (15 MB max, enforced again by the API) pass through the session proxy
    // and a Server Action.
    proxyClientMaxBodySize: "16mb",
    serverActions: { bodySizeLimit: "16mb" },
  },
  headers: () =>
    Promise.resolve([
      { source: "/:path*", headers: securityHeaders },
      // Responses src/proxy.ts never sees are not pages: they may load and frame nothing.
      ...["/robots.txt", "/api/health"].map((source) => ({
        source,
        headers: [
          {
            key: "Content-Security-Policy",
            value:
              "default-src 'none'; base-uri 'none'; form-action 'none'; frame-ancestors 'none'",
          },
        ],
      })),
      // Admin documents and API responses are never stored by browsers or shared caches.
      {
        source: "/((?!_next/static|_next/image).*)",
        headers: [{ key: "Cache-Control", value: "private, no-store" }],
      },
    ]),
};

// Env is validated by src/env.ts during prerender (build) and src/instrumentation.ts at boot.
export default config;
