import { forwardedHeaders, requestContext } from "@repo/auth";
import { NextResponse } from "next/server";

import { authConfig } from "@/lib/auth";
import { readCapped } from "@/lib/read-capped";

/**
 * Razorpay webhooks, relayed to the API, which is not exposed to the internet. The body is
 * passed on byte for byte: its HMAC signature (`X-Razorpay-Signature`) is verified by the API
 * over these exact bytes, and the event id header lets it drop replays. Nothing is trusted or
 * parsed here.
 */

const MAX_BYTES = 256 * 1024;
const SIGNATURE = /^[0-9a-f]{64}$/;
const EVENT_ID = /^[A-Za-z0-9_-]{1,100}$/;

function refuse(status: number, detail: string): NextResponse {
  return NextResponse.json({ code: "webhook_invalid", detail }, { status });
}

export async function POST(request: Request): Promise<NextResponse> {
  const signature = request.headers.get("x-razorpay-signature") ?? "";
  if (!SIGNATURE.test(signature)) return refuse(400, "Missing or malformed signature.");
  const declared = Number(request.headers.get("content-length") ?? "0");
  if (declared > MAX_BYTES) return refuse(413, "Body too large.");
  const body = await readCapped(request, MAX_BYTES);
  if (body === null) return refuse(413, "Body too large.");

  const headers: Record<string, string> = {
    ...forwardedHeaders(await requestContext()),
    "Content-Type": "application/json",
    "X-Razorpay-Signature": signature,
  };
  const eventId = request.headers.get("x-razorpay-event-id");
  if (eventId !== null && EVENT_ID.test(eventId)) headers["X-Razorpay-Event-Id"] = eventId;
  try {
    const response = await fetch(new URL("/payments/razorpay/webhook", authConfig.apiUrl), {
      method: "POST",
      headers,
      body,
      cache: "no-store",
      redirect: "error",
      signal: AbortSignal.timeout(10_000),
    });
    // Razorpay retries anything but 2xx, which is what we want for a 5xx here.
    return new NextResponse(null, {
      status: response.ok ? 204 : response.status,
      headers: { "Cache-Control": "no-store" },
    });
  } catch {
    return refuse(502, "Upstream unavailable.");
  }
}
