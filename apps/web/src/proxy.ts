import { sessionProxy } from "@repo/auth/proxy";
import type { NextRequest, NextResponse } from "next/server";

import { parseServerEnv } from "./env-schema.ts";
import { storefrontAuth } from "./lib/auth-config.ts";

const auth = storefrontAuth(parseServerEnv(process.env));

/** CSRF cookie issuance and silent token refresh before every page and Server Action. */
export async function proxy(request: NextRequest): Promise<NextResponse> {
  return (await sessionProxy(auth, request)).response;
}

export const config = {
  matcher: ["/((?!_next/static|_next/image|favicon.ico|robots.txt|api/health|styleguide).*)"],
};
