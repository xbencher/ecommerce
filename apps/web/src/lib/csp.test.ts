import { describe, expect, it } from "vitest";

import type { BrowserOrigins, ServerEnv } from "../env-schema.ts";

import { storefrontCsp } from "./csp.ts";

const env: ServerEnv = {
  NODE_ENV: "production",
  BRAND_NAME: "Maison",
  SITE_URL: "https://shop.example.com",
  API_INTERNAL_URL: "http://api:8000",
  TURNSTILE_SITE_KEY: "0x4AAAAAAAAAAAAAAAAAAAAA",
};
const origins: BrowserOrigins = {
  NODE_ENV: "production",
  MEDIA_PUBLIC_BASE_URL: "https://media.example.com/catalog-media",
  S3_PRESIGN_ENDPOINT_URL: "https://uploads.example.com",
};

describe("storefrontCsp", () => {
  it("allows Razorpay only on the payment pages", () => {
    for (const page of ["/checkout", "/orders/ord_123", "/orders/ord_123/"]) {
      expect(storefrontCsp(page, env, origins)).toContain("https://checkout.razorpay.com");
    }
    for (const page of ["/", "/bandanas", "/account/orders", "/orders/ord_1/invoice", "/bag"]) {
      expect(storefrontCsp(page, env, origins)).not.toContain("razorpay");
    }
  });

  it("allows the media and upload hosts by origin, and Turnstile everywhere", () => {
    const policy = storefrontCsp("/", env, origins);
    expect(policy).toContain(
      "img-src 'self' data: blob: https://media.example.com https://uploads.example.com",
    );
    expect(policy).toContain(
      "script-src 'self' 'unsafe-inline' https://challenges.cloudflare.com;",
    );
    expect(policy).toContain("upgrade-insecure-requests");
    expect(policy).not.toContain("unsafe-eval");
  });
});
