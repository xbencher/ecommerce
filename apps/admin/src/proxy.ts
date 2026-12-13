import { redirectTo, sessionProxy, trailingSlashRedirect } from "@repo/auth/proxy";
import type { NextRequest, NextResponse } from "next/server";

import { parseBrowserOrigins, parseServerEnv } from "./env-schema.ts";
import { adminAuth } from "./lib/auth-config.ts";
import { adminCsp } from "./lib/csp.ts";

const env = parseServerEnv(process.env);
const origins = parseBrowserOrigins(process.env);
const auth = adminAuth(env);

/**
 * Every admin page needs a session: without one, go to sign-in. Pages still verify the
 * session with the API; this only saves a round trip for the obvious case.
 *
 * Each response gets a fresh CSP nonce (lib/csp.ts). The policy goes on the forwarded request
 * too: Next reads the nonce from it and stamps it on the scripts it renders.
 */
export async function proxy(request: NextRequest): Promise<NextResponse> {
  const slash = trailingSlashRedirect(request);
  if (slash !== null) return slash;
  const { policy } = adminCsp(env, origins);
  request.headers.set("Content-Security-Policy", policy);
  const { response, signedIn } = await sessionProxy(auth, request);
  response.headers.set("Content-Security-Policy", policy);
  const path = request.nextUrl.pathname;
  // Sign-in and invitations are for people without a session yet.
  if (signedIn || path.startsWith("/login") || path === "/accept-invite") return response;
  const redirect = redirectTo(new URL("/login", request.url), 307);
  for (const cookie of response.cookies.getAll()) redirect.cookies.set(cookie);
  return redirect;
}

export const config = {
  matcher: ["/((?!_next/static|_next/image|favicon.ico|icon.svg|robots.txt|api/health).*)"],
};
