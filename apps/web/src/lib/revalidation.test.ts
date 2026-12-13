import { describe, expect, it } from "vitest";

import { sign, verifyRevalidation, type SignedRequest, type Verdict } from "./revalidation.ts";

type Rejection = [
  label: string,
  overrides: Partial<SignedRequest>,
  reason: Extract<Verdict, { ok: false }>["reason"],
];

const SECRET = "s".repeat(40);
const NOW = 1_800_000_000;
const BODY = JSON.stringify({
  tags: ["catalog", "catalog:nav", "product:01a264e4-c8f8-78a1-8455-fdd0a9a626fd"],
});

function signed(overrides: Partial<SignedRequest> = {}): SignedRequest {
  const timestamp = String(NOW);
  return {
    secrets: [SECRET],
    timestamp,
    signature: sign(SECRET, timestamp, BODY),
    body: BODY,
    nowSeconds: NOW,
    ...overrides,
  };
}

describe("verifyRevalidation", () => {
  it("accepts a correctly signed, fresh request", () => {
    expect(verifyRevalidation(signed())).toEqual({
      ok: true,
      tags: ["catalog", "catalog:nav", "product:01a264e4-c8f8-78a1-8455-fdd0a9a626fd"],
    });
  });

  it("accepts the previous secret while it is being rotated", () => {
    const rotating = { secrets: ["n".repeat(40), SECRET] };
    expect(verifyRevalidation(signed(rotating)).ok).toBe(true);
    const retired = { secrets: ["n".repeat(40)] };
    expect(verifyRevalidation(signed(retired))).toEqual({ ok: false, reason: "signature" });
  });

  it("matches the worker's signature format", () => {
    // Same vector as the worker test: HMAC-SHA256("key", "1700000000." + body).
    expect(sign("key", "1700000000", '{"tags":["catalog"]}')).toBe(
      "sha256=42e12c38ec76f14920aad258f8c4bbba3e5a927c9b0c9a0ce0952bb0a6f6127a",
    );
  });

  it.each([
    ["a missing signature", { signature: null }, "signature"],
    ["a wrong secret", { secrets: ["x".repeat(40)] }, "signature"],
    ["no configured secret", { secrets: [] }, "signature"],
    ["a tampered body", { body: BODY.replace("catalog:nav", "catalog:all") }, "signature"],
    ["a missing timestamp", { timestamp: null }, "timestamp"],
    ["a stale timestamp", { nowSeconds: NOW + 301 }, "timestamp"],
    ["a future timestamp", { nowSeconds: NOW - 301 }, "timestamp"],
    ["a non-numeric timestamp", { timestamp: "soon" }, "timestamp"],
  ] satisfies Rejection[])("rejects %s", (_label, overrides, reason) => {
    expect(verifyRevalidation(signed(overrides))).toEqual({ ok: false, reason });
  });

  it.each([
    ["not JSON", "tags=catalog"],
    ["no tags", JSON.stringify({ tags: [] })],
    ["unexpected fields", JSON.stringify({ tags: ["catalog"], path: "/" })],
    ["a malformed tag", JSON.stringify({ tags: ["../../etc"] })],
  ])("rejects a signed body with %s", (_label, body) => {
    const timestamp = String(NOW);
    const request = signed({ body, signature: sign(SECRET, timestamp, body) });
    expect(verifyRevalidation(request)).toEqual({ ok: false, reason: "body" });
  });
});
