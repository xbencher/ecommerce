import { sessionProxy } from "@repo/auth/proxy";
import type { NextRequest, NextResponse } from "next/server";

import { parseServerEnv } from "./env-schema.ts";
import { storefrontAuth } from "./lib/auth-config.ts";
import { listingRobots } from "./lib/indexing.ts";

const auth = storefrontAuth(parseServerEnv(process.env));

/**
 * CSRF cookie issuance and silent token refresh before every page and Server Action; refined
 * listing views are marked noindex here (see lib/indexing.ts).
 */
export async function proxy(request: NextRequest): Promise<NextResponse> {
  const { response } = await sessionProxy(auth, request);
  const robots = listingRobots(request.nextUrl.searchParams);
  if (robots !== null) response.headers.set("X-Robots-Tag", robots);
  return response;
}

export const config = {
  matcher: [
    "/((?!_next/static|_next/image|favicon.ico|robots.txt|sitemap.xml|sitemaps/|api/health|api/webhooks/|styleguide|.*/opengraph-image).*)",
  ],
};
