import { createHmac, timingSafeEqual } from "node:crypto";

import { z } from "zod";

/**
 * Verification for the worker's catalog revalidation webhook (ADR 0011).
 *
 * The worker signs "<unix seconds>.<raw body>" with HMAC-SHA256 and the shared
 * REVALIDATE_SECRET. A request is accepted only with a valid signature and a
 * timestamp within five minutes; a replay inside that window can only repeat an
 * idempotent cache refresh. While the secret is being rotated, the storefront also
 * accepts REVALIDATE_SECRET_PREVIOUS, so web and worker can restart one at a time.
 */
export const SIGNATURE_HEADER = "x-revalidate-signature";
export const TIMESTAMP_HEADER = "x-revalidate-timestamp";
export const MAX_BODY_BYTES = 16_384;
const MAX_SKEW_SECONDS = 300;

// Tags as the API writes them: catalog, catalog:nav, redirects, product:<uuid>, category:<uuid>.
const tagSchema = z
  .string()
  .regex(/^[a-z][a-z0-9_-]*(:[0-9a-f-]{1,64}|:[a-z]+)?$/)
  .max(100);
const bodySchema = z.strictObject({ tags: z.array(tagSchema).min(1).max(200) });

export type Verdict =
  | { readonly ok: true; readonly tags: readonly string[] }
  | { readonly ok: false; readonly reason: "signature" | "timestamp" | "body" };

export interface SignedRequest {
  /** The current secret first, then the one being retired (if any). */
  readonly secrets: readonly string[];
  readonly timestamp: string | null;
  readonly signature: string | null;
  readonly body: string;
  readonly nowSeconds: number;
}

export function sign(secret: string, timestamp: string, body: string): string {
  const digest = createHmac("sha256", secret).update(`${timestamp}.${body}`).digest("hex");
  return `sha256=${digest}`;
}

function sameSignature(expected: string, received: string): boolean {
  const a = Buffer.from(expected);
  const b = Buffer.from(received);
  return a.length === b.length && timingSafeEqual(a, b);
}

export function verifyRevalidation(request: SignedRequest): Verdict {
  const { secrets, timestamp, signature, body, nowSeconds } = request;
  if (timestamp === null || !/^\d{1,12}$/.test(timestamp)) {
    return { ok: false, reason: "timestamp" };
  }
  if (Math.abs(nowSeconds - Number(timestamp)) > MAX_SKEW_SECONDS) {
    return { ok: false, reason: "timestamp" };
  }
  // Checked before parsing: unauthenticated bodies are never interpreted.
  // Every secret is checked (no early exit), so timing does not reveal which one matched.
  const matches = secrets.map((secret) =>
    signature === null ? false : sameSignature(sign(secret, timestamp, body), signature),
  );
  if (!matches.includes(true)) {
    return { ok: false, reason: "signature" };
  }
  let parsed: unknown;
  try {
    parsed = JSON.parse(body);
  } catch {
    return { ok: false, reason: "body" };
  }
  const result = bodySchema.safeParse(parsed);
  return result.success ? { ok: true, tags: result.data.tags } : { ok: false, reason: "body" };
}
