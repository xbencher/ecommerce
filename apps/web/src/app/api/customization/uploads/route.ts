import { forwardedHeaders, verifyCsrfValue } from "@repo/auth";
import { type NextRequest, NextResponse } from "next/server";

import { env } from "@/env";
import { authConfig } from "@/lib/auth";
import { currentOwner } from "@/lib/customization";

/**
 * Customer image uploads, relayed to the API (which scans, re-encodes and stores them in the
 * private bucket). A route handler rather than a Server Action: images are up to 25 MB and are
 * sent as the raw request body, never base64 in a form.
 */

const IMAGE_TYPES: ReadonlySet<string> = new Set(["image/jpeg", "image/png", "image/webp"]);
// The API applies each product's own (smaller or equal) limit.
const MAX_BYTES = 25 * 1024 * 1024;
const UUID = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/;

function problem(status: number, detail: string): NextResponse {
  return NextResponse.json({ code: "upload_rejected", detail }, { status });
}

/** Same-site only: the browser says where the request came from, and must not be lying. */
function sameOrigin(request: NextRequest): boolean {
  const site = request.headers.get("sec-fetch-site");
  if (site !== null && site !== "same-origin") return false;
  const origin = request.headers.get("origin");
  return origin === null || origin === new URL(env.SITE_URL).origin;
}

/** Reads the body, stopping as soon as it passes the limit instead of buffering it all. */
async function readCapped(request: NextRequest): Promise<Uint8Array<ArrayBuffer> | null> {
  const reader = request.body?.getReader();
  if (reader === undefined) return new Uint8Array();
  const chunks: Uint8Array[] = [];
  let size = 0;
  for (;;) {
    const { done, value } = await reader.read();
    if (done) break;
    size += value.byteLength;
    if (size > MAX_BYTES) {
      await reader.cancel();
      return null;
    }
    chunks.push(value);
  }
  const body = new Uint8Array(size);
  let offset = 0;
  for (const chunk of chunks) {
    body.set(chunk, offset);
    offset += chunk.byteLength;
  }
  return body;
}

export async function POST(request: NextRequest): Promise<NextResponse> {
  if (
    !sameOrigin(request) ||
    !(await verifyCsrfValue(authConfig, request.headers.get("x-csrf-token")))
  ) {
    return problem(403, "This page has expired. Reload it to carry on; your design is kept.");
  }
  const productId = request.nextUrl.searchParams.get("product_id") ?? "";
  if (!UUID.test(productId)) return problem(422, "Choose a product to customise first.");
  const contentType = request.headers.get("content-type") ?? "";
  if (!IMAGE_TYPES.has(contentType)) return problem(415, "Upload a JPEG, PNG or WebP image.");
  const declared = Number(request.headers.get("content-length") ?? "0");
  if (declared > MAX_BYTES) return problem(413, "Images must be 25 MB or smaller.");
  const body = await readCapped(request);
  if (body === null) return problem(413, "Images must be 25 MB or smaller.");

  const owner = await currentOwner(true);
  if (owner === null) return problem(401, "Reload the page and try again.");
  const target = new URL("/customization/uploads", authConfig.apiUrl);
  target.searchParams.set("product_id", productId);
  const headers = {
    ...forwardedHeaders(owner.context),
    ...owner.headers,
    "Content-Type": contentType,
  };
  try {
    const response = await fetch(target, {
      method: "POST",
      headers,
      body,
      cache: "no-store",
      redirect: "error",
      signal: AbortSignal.timeout(60_000),
    });
    const payload: unknown = await response.json();
    return NextResponse.json(payload, {
      status: response.status,
      headers: { "Cache-Control": "no-store" },
    });
  } catch {
    return problem(502, "We couldn't reach the atelier just now. Please try again.");
  }
}
