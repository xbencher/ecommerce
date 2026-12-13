import { describe, expect, it } from "vitest";

import type { BrowserOrigins, ServerEnv } from "../env-schema.ts";

import { adminCsp } from "./csp.ts";

const env: ServerEnv = {
  NODE_ENV: "production",
  BRAND_NAME: "Maison",
  ADMIN_URL: "https://admin.example.com",
  API_INTERNAL_URL: "http://api:8000",
  TURNSTILE_SITE_KEY: "0x4AAAAAAAAAAAAAAAAAAAAA",
};
const origins: BrowserOrigins = {
  NODE_ENV: "production",
  MEDIA_PUBLIC_BASE_URL: "https://media.example.com/catalog-media",
  S3_PRESIGN_ENDPOINT_URL: "https://uploads.example.com",
};

describe("adminCsp", () => {
  it("uses a fresh nonce for each response, with no inline or eval", () => {
    const first = adminCsp(env, origins);
    const second = adminCsp(env, origins);
    expect(first.nonce).not.toBe(second.nonce);
    expect(first.policy).toContain(`script-src 'self' 'nonce-${first.nonce}' 'strict-dynamic'`);
    expect(first.policy).not.toContain("unsafe-inline' https");
    expect(first.policy).not.toMatch(/script-src[^;]*'unsafe-inline'/);
    expect(first.policy).not.toContain("unsafe-eval");
  });

  it("never allows the payment provider, and images only from the media hosts", () => {
    const { policy } = adminCsp(env, origins);
    expect(policy).not.toContain("razorpay");
    expect(policy).toContain(
      "img-src 'self' data: blob: https://media.example.com https://uploads.example.com;",
    );
  });
});
