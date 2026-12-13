import { clientContextFrom, cookieNames, serverApi } from "@repo/auth";
import { redirectTo, sessionProxy, trailingSlashRedirect } from "@repo/auth/proxy";
import { NextResponse, type NextRequest } from "next/server";

import { parseBrowserOrigins, parseServerEnv } from "./env-schema.ts";
import { storefrontAuth } from "./lib/auth-config.ts";
import { storefrontCsp } from "./lib/csp.ts";
import { guestCookieName } from "./lib/guest-cookie.ts";
import { listingRobots } from "./lib/indexing.ts";
import {
  needsCheck,
  ownRouteAnswer,
  PathCache,
  resolvePath,
  type PathAnswer,
} from "./lib/path-status.ts";

const env = parseServerEnv(process.env);
const origins = parseBrowserOrigins(process.env);
const auth = storefrontAuth(env);

// Path answers (lib/path-status.ts): a minute is short next to how often slugs change, and the
// revalidation webhook already refreshes the pages themselves.
const paths = new PathCache(5000, 60_000);
const ASK_TIMEOUT_MS = 1500;
// Deeper than any route in src/app (the catch-all lives under /pages only).
const NO_ROUTE = "/_/_/_/_/_";

/** The API's answer for a path, or null when it could not give one in time. */
async function askApi(request: NextRequest, path: string) {
  try {
    const result = await serverApi(auth, clientContextFrom(request.headers)).GET(
      "/catalog/resolve",
      { params: { query: { path } }, signal: AbortSignal.timeout(ASK_TIMEOUT_MS) },
    );
    return result.data ?? null;
  } catch {
    return null;
  }
}

/** A real 404 or redirect for a URL the page would only discover after streaming began. */
function answer(request: NextRequest, found: PathAnswer, csp: string): NextResponse | null {
  if (found.kind === "redirect") {
    const target = new URL(found.location, env.SITE_URL);
    // Filters and campaign parameters survive a moved URL unless the target sets its own.
    if (target.search === "") target.search = request.nextUrl.search;
    return redirectTo(target, found.status);
  }
  if (found.kind === "missing") {
    // Rewritten (the address bar keeps the URL) to a path no route matches, so Next serves its
    // prerendered not-found page with a real 404. Next ignores a status set on a rewrite.
    const response = NextResponse.rewrite(new URL(NO_ROUTE, request.url));
    response.headers.set("Content-Security-Policy", csp);
    response.headers.set("X-Robots-Tag", "noindex");
    return response;
  }
  return null;
}

const sessionCookies = [
  cookieNames(auth).access,
  cookieNames(auth).refresh,
  guestCookieName(auth.appUrl),
];

/** Whether the visitor has a session (signed in, or a guest) that could hold a bag. */
function hasSession(request: NextRequest): boolean {
  return sessionCookies.some((name) => request.cookies.has(name));
}

/**
 * Before every page and Server Action: real status codes for unknown and moved catalog URLs,
 * and for unknown paths below the site's own routes (lib/path-status.ts); CSRF cookie issuance and silent token refresh; the page's
 * Content-Security-Policy (lib/csp.ts, ADR 0019); noindex on refined listing views
 * (lib/indexing.ts).
 */
export async function proxy(request: NextRequest): Promise<NextResponse> {
  const slash = trailingSlashRedirect(request);
  if (slash !== null) return slash;
  const { pathname } = request.nextUrl;
  const csp = storefrontCsp(pathname, env, origins);
  if (
    (request.method === "GET" || request.method === "HEAD") &&
    pathname === "/checkout" &&
    !hasSession(request)
  ) {
    // No session of any kind means no bag: a real redirect instead of the page's own, which
    // could only happen after its shell had streamed.
    return redirectTo(new URL("/bag", request.url), 307);
  }
  if (request.method === "GET" || request.method === "HEAD") {
    // The site's own routes are known here; catalog and editorial paths are asked of the API.
    const own = ownRouteAnswer(pathname);
    const found =
      own ??
      (needsCheck(pathname)
        ? await resolvePath(pathname, paths, (path) => askApi(request, path))
        : undefined);
    const early = found === undefined ? null : answer(request, found, csp);
    if (early !== null) return early;
  }
  const { response } = await sessionProxy(auth, request);
  response.headers.set("Content-Security-Policy", csp);
  const robots = listingRobots(request.nextUrl.searchParams);
  if (robots !== null) response.headers.set("X-Robots-Tag", robots);
  return response;
}

export const config = {
  matcher: [
    "/((?!_next/static|_next/image|favicon.ico|robots.txt|sitemap.xml|sitemaps/|api/health|api/webhooks/|.*/opengraph-image).*)",
  ],
};
