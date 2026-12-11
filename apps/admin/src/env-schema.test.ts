import { describe, expect, it } from "vitest";

import { parseServerEnv } from "./env-schema.ts";

const valid = {
  NODE_ENV: "production",
  BRAND_NAME: "Maison Example",
  ADMIN_URL: "https://admin.example.com",
  API_INTERNAL_URL: "http://api:8000",
  TURNSTILE_SITE_KEY: "0x4AAAAAAAreal-site-key",
} as const;

describe("parseServerEnv", () => {
  it("accepts a complete production configuration", () => {
    expect(parseServerEnv(valid).BRAND_NAME).toBe("Maison Example");
  });

  it("rejects a missing brand name", () => {
    expect(() => parseServerEnv({ ...valid, BRAND_NAME: "  " })).toThrow(/BRAND_NAME/);
  });

  it("rejects non-http URLs", () => {
    expect(() => parseServerEnv({ ...valid, API_INTERNAL_URL: "javascript:alert(1)" })).toThrow(
      /API_INTERNAL_URL/,
    );
  });

  it("requires https for a public production site", () => {
    expect(() => parseServerEnv({ ...valid, ADMIN_URL: "http://admin.example.com" })).toThrow(
      /https/,
    );
  });

  it("allows plain http on localhost for local production builds", () => {
    expect(parseServerEnv({ ...valid, ADMIN_URL: "http://localhost:3001" }).ADMIN_URL).toBe(
      "http://localhost:3001",
    );
  });

  it("refuses Cloudflare's test Turnstile key on a public production site", () => {
    expect(() =>
      parseServerEnv({ ...valid, TURNSTILE_SITE_KEY: "1x00000000000000000000AA" }),
    ).toThrow(/TURNSTILE_SITE_KEY/);
    expect(
      parseServerEnv({
        ...valid,
        ADMIN_URL: "http://localhost:3001",
        TURNSTILE_SITE_KEY: "1x00000000000000000000AA",
      }).TURNSTILE_SITE_KEY,
    ).toBe("1x00000000000000000000AA");
  });
});
