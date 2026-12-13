import { NextResponse, type NextRequest } from "next/server";

import { serverApi } from "./api.ts";
import { clientContextFrom } from "./client-context.ts";
import { cookieNames, cookieOptions, type AuthConfig } from "./config.ts";
import { newCsrfToken } from "./csrf-token.ts";
import { writeTokens, type SessionTokens } from "./session-cookies.ts";

type RefreshOutcome =
  | { readonly kind: "refreshed"; readonly tokens: SessionTokens }
  | { readonly kind: "ended" }
  | { readonly kind: "unavailable" };

async function refresh(
  config: AuthConfig,
  request: NextRequest,
  refreshToken: string,
): Promise<RefreshOutcome> {
  const api = serverApi(config, clientContextFrom(request.headers));
  const body = { refresh_token: refreshToken };
  try {
    const result = await (config.realm === "admin"
      ? api.POST("/admin/auth/refresh", { body })
      : api.POST("/auth/refresh", { body }));
    if (result.data !== undefined) return { kind: "refreshed", tokens: result.data };
    return result.response.status === 401 ? { kind: "ended" } : { kind: "unavailable" };
  } catch {
    // API unreachable: keep the refresh cookie and let the page render signed-out.
    return { kind: "unavailable" };
  }
}

export interface SessionProxyResult {
  readonly response: NextResponse;
  /** Whether the request now carries an access token (fresh or refreshed). */
  readonly signedIn: boolean;
}

/**
 * Runs before every page and Server Action (Next 16 `proxy.ts`):
 * 1. issues the CSRF synchronizer cookie on first visit;
 * 2. when the access cookie has lapsed but a refresh cookie exists, rotates the pair.
 * Changes are written to the outgoing response *and* to the forwarded request, so the page
 * rendered by this same request already sees the new values.
 */
export async function sessionProxy(
  config: AuthConfig,
  request: NextRequest,
): Promise<SessionProxyResult> {
  const names = cookieNames(config);
  const issuedCsrf = request.cookies.has(names.csrf) ? undefined : newCsrfToken();
  if (issuedCsrf !== undefined) request.cookies.set(names.csrf, issuedCsrf);

  let outcome: RefreshOutcome | undefined;
  const refreshToken = request.cookies.get(names.refresh)?.value;
  if (!request.cookies.has(names.access) && refreshToken !== undefined) {
    outcome = await refresh(config, request, refreshToken);
    if (outcome.kind === "refreshed") {
      request.cookies.set(names.access, outcome.tokens.access_token);
      request.cookies.set(names.refresh, outcome.tokens.refresh_token);
    } else if (outcome.kind === "ended") {
      request.cookies.delete(names.refresh);
    }
  }

  const response = NextResponse.next({ request: { headers: request.headers } });
  if (issuedCsrf !== undefined) {
    response.cookies.set(names.csrf, issuedCsrf, cookieOptions(config.appUrl));
  }
  if (outcome?.kind === "refreshed") writeTokens(response.cookies, config, outcome.tokens);
  if (outcome?.kind === "ended") {
    response.cookies.delete(names.access);
    response.cookies.delete(names.refresh);
  }
  return { response, signedIn: request.cookies.has(names.access) };
}

/**
 * A redirect that says what its (empty) body is: browsers ignore it, but a response without a
 * Content-Type invites sniffing and fails the DAST gate (ZAP 10019, ADR 0006).
 */
export function redirectTo(url: URL, status: 301 | 302 | 303 | 307 | 308): NextResponse {
  const response = NextResponse.redirect(url, status);
  response.headers.set("Content-Type", "text/plain; charset=utf-8");
  return response;
}

/**
 * One address per page: `/x/` moves to `/x` (query kept). Replaces Next's built-in redirect
 * (`skipTrailingSlashRedirect` in next.config.ts), which sends no Content-Type.
 */
export function trailingSlashRedirect(request: NextRequest): NextResponse | null {
  const { pathname } = request.nextUrl;
  if (pathname === "/" || !pathname.endsWith("/")) return null;
  const target = new URL(request.url);
  target.pathname = pathname.replace(/\/+$/, "") || "/";
  return redirectTo(target, 308);
}
