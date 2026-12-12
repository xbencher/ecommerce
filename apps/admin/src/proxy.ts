import { sessionProxy } from "@repo/auth/proxy";
import { NextResponse, type NextRequest } from "next/server";

import { parseServerEnv } from "./env-schema.ts";
import { adminAuth } from "./lib/auth-config.ts";

const auth = adminAuth(parseServerEnv(process.env));

/**
 * Every admin page needs a session: without one, go to sign-in. Pages still verify the
 * session with the API; this only saves a round trip for the obvious case.
 */
export async function proxy(request: NextRequest): Promise<NextResponse> {
  const { response, signedIn } = await sessionProxy(auth, request);
  const path = request.nextUrl.pathname;
  // Sign-in and invitations are for people without a session yet.
  if (signedIn || path.startsWith("/login") || path === "/accept-invite") return response;
  const redirect = NextResponse.redirect(new URL("/login", request.url));
  for (const cookie of response.cookies.getAll()) redirect.cookies.set(cookie);
  return redirect;
}

export const config = {
  matcher: ["/((?!_next/static|_next/image|favicon.ico|robots.txt|api/health).*)"],
};
