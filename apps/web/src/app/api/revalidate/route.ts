import "server-only";

import { revalidateTag } from "next/cache";

import { runtimeSecrets } from "@/env";
import {
  MAX_BODY_BYTES,
  SIGNATURE_HEADER,
  TIMESTAMP_HEADER,
  verifyRevalidation,
} from "@/lib/revalidation";

const NO_STORE = { "Cache-Control": "no-store" };

function reply(status: number, body: Record<string, unknown>): Response {
  return Response.json(body, { status, headers: NO_STORE });
}

/** The body as text, or null once it passes `limit` bytes (stops reading there). */
async function readCapped(request: Request, limit: number): Promise<string | null> {
  if (request.body === null) {
    return "";
  }
  const reader = request.body.getReader();
  const chunks: Uint8Array[] = [];
  let size = 0;
  for (;;) {
    const { done, value } = await reader.read();
    if (done) {
      break;
    }
    size += value.byteLength;
    if (size > limit) {
      await reader.cancel();
      return null;
    }
    chunks.push(value);
  }
  return Buffer.concat(chunks).toString("utf8");
}

/** Catalog changed: expire the tagged data now (prices must never be served stale). */
export async function POST(request: Request): Promise<Response> {
  const declared = Number(request.headers.get("content-length") ?? "0");
  const body = declared > MAX_BODY_BYTES ? null : await readCapped(request, MAX_BODY_BYTES);
  if (body === null) {
    return reply(413, { error: "too_large" });
  }
  const { REVALIDATE_SECRET, REVALIDATE_SECRET_PREVIOUS } = runtimeSecrets();
  const verdict = verifyRevalidation({
    secrets:
      REVALIDATE_SECRET_PREVIOUS === undefined
        ? [REVALIDATE_SECRET]
        : [REVALIDATE_SECRET, REVALIDATE_SECRET_PREVIOUS],
    timestamp: request.headers.get(TIMESTAMP_HEADER),
    signature: request.headers.get(SIGNATURE_HEADER),
    body,
    nowSeconds: Math.floor(Date.now() / 1000),
  });
  if (!verdict.ok) {
    // One generic answer: the caller learns nothing about which check failed. The worker
    // logs the rejection on its side (worker.revalidate_rejected).
    return reply(401, { error: "unauthorized" });
  }
  for (const tag of verdict.tags) {
    revalidateTag(tag, { expire: 0 });
  }
  return reply(200, { revalidated: verdict.tags.length });
}
