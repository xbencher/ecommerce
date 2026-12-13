import { forwardedHeaders, requestContext } from "@repo/auth";
import { NextResponse } from "next/server";

import { env } from "@/env";
import { authConfig } from "@/lib/auth";

import { SIGNED_LINK } from "../../link-token.ts";

/**
 * One-click unsubscribe (RFC 8058). Newsletter emails name this address in their
 * `List-Unsubscribe` header; the mail client POSTs `List-Unsubscribe=One-Click` here and the
 * subscriber leaves the list without opening a page. The signed token is checked by the API.
 *
 * A GET never unsubscribes (link scanners fetch every URL in a message): it opens the
 * unsubscribe page, which asks first.
 */

const NO_STORE = { "Cache-Control": "no-store" };

function token(request: Request): string | null {
  const value = new URL(request.url).searchParams.get("token");
  return value !== null && SIGNED_LINK.test(value) ? value : null;
}

export async function POST(request: Request): Promise<NextResponse> {
  const signed = token(request);
  if (signed === null) {
    return NextResponse.json(
      { code: "link_invalid", detail: "This unsubscribe link is not valid." },
      { status: 400, headers: NO_STORE },
    );
  }
  try {
    const response = await fetch(new URL("/newsletter/unsubscribe", authConfig.apiUrl), {
      method: "POST",
      headers: {
        ...forwardedHeaders(await requestContext()),
        "Content-Type": "application/json",
      },
      body: JSON.stringify({ token: signed }),
      cache: "no-store",
      redirect: "error",
      signal: AbortSignal.timeout(10_000),
    });
    return new NextResponse(null, {
      status: response.ok ? 200 : response.status,
      headers: NO_STORE,
    });
  } catch {
    return NextResponse.json(
      { code: "unavailable", detail: "Please try again shortly." },
      { status: 503, headers: NO_STORE },
    );
  }
}

export function GET(request: Request): NextResponse {
  const signed = token(request);
  // The site's own address, never the Host the request named.
  const page = new URL("/newsletter/unsubscribe", env.SITE_URL);
  if (signed !== null) page.hash = `token=${signed}`;
  const response = NextResponse.redirect(page, 303);
  response.headers.set("Cache-Control", "no-store");
  return response;
}
