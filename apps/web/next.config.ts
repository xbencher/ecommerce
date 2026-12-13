import path from "node:path";

import type { NextConfig } from "next";

const isProduction = process.env.NODE_ENV === "production";

/**
 * Image delivery (ADR 0012). Behind Cloudflare (`IMAGE_CDN=cloudflare`) next/image builds
 * Image Transformations URLs: resizing and AVIF/WebP happen at the edge, next to the cached
 * R2 objects, never on the origin. Without it (local stacks) images are served as uploaded:
 * already re-encoded by the API, just not resized.
 */
const images: NextConfig["images"] =
  process.env["IMAGE_CDN"] === "cloudflare"
    ? { loader: "custom", loaderFile: "./src/lib/image-loader.ts" }
    : { unoptimized: true };

// Headers for every response. The Content-Security-Policy is written per page by src/proxy.ts.
const securityHeaders = [
  { key: "X-Content-Type-Options", value: "nosniff" },
  { key: "Referrer-Policy", value: "strict-origin-when-cross-origin" },
  { key: "X-Frame-Options", value: "DENY" },
  { key: "Cross-Origin-Opener-Policy", value: "same-origin" },
  { key: "Cross-Origin-Resource-Policy", value: "same-origin" },
  { key: "Permissions-Policy", value: "camera=(), microphone=(), geolocation=(), payment=(self)" },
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
  // Catalog pages are cached data (`"use cache"` + tags), revalidated by the admin webhook.
  cacheComponents: true,
  partialPrefetching: true,
  cacheLife: {
    // Admin edits expire tagged entries at once (webhook); time-based refresh is a backstop.
    catalog: { stale: 300, revalidate: 3600, expire: 86_400 },
  },
  images,
  experimental: {
    // Subresource Integrity on the framework's script files: the storefront CSP cannot use
    // nonces with Partial Prerendering, so script files are pinned by hash instead (ADR 0019).
    sri: { algorithm: "sha256" },
    // The container's root filesystem is read-only: regenerated pages stay in memory instead
    // of being written under .next/server (each instance keeps its own copy either way).
    isrFlushToDisk: false,
  },
  headers: () =>
    Promise.resolve([
      { source: "/:path*", headers: securityHeaders },
      // Responses src/proxy.ts never sees are not pages: they may load and frame nothing.
      ...[
        "/robots.txt",
        "/sitemap.xml",
        "/sitemaps/:path*",
        "/api/health",
        "/api/webhooks/:path*",
      ].map((source) => ({
        source,
        headers: [
          {
            key: "Content-Security-Policy",
            value:
              "default-src 'none'; base-uri 'none'; form-action 'none'; frame-ancestors 'none'",
          },
        ],
      })),
      // Razorpay Checkout opens bank and 3-D Secure pages in pop-ups that report back to this
      // window; only the pages that open it relax the opener policy (ADR 0014). Listed last,
      // so it replaces the site-wide value there.
      ...["/checkout", "/orders/:order"].map((source) => ({
        source,
        headers: [{ key: "Cross-Origin-Opener-Policy", value: "same-origin-allow-popups" }],
      })),
    ]),
};

// Env is validated by src/env.ts during prerender (build) and src/instrumentation.ts at boot.
export default config;
