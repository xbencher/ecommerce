import { describe, expect, it } from "vitest";

import { parseRuntimeSecrets, parseServerEnv } from "./env-schema.ts";

const valid = {
  NODE_ENV: "production",
  BRAND_NAME: "Maison Example",
  SITE_URL: "https://shop.example.com",
  API_INTERNAL_URL: "http://api:8000",
  TURNSTILE_SITE_KEY: "0x4AAAAAAAreal-site-key",
};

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
    expect(() => parseServerEnv({ ...valid, SITE_URL: "http://shop.example.com" })).toThrow(
      /https/,
    );
  });

  it("allows plain http on localhost for local production builds", () => {
    expect(parseServerEnv({ ...valid, SITE_URL: "http://localhost:3000" }).SITE_URL).toBe(
      "http://localhost:3000",
    );
  });

  it("refuses Cloudflare's test Turnstile key on a public production site", () => {
    expect(() =>
      parseServerEnv({ ...valid, TURNSTILE_SITE_KEY: "1x00000000000000000000AA" }),
    ).toThrow(/TURNSTILE_SITE_KEY/);
    expect(
      parseServerEnv({
        ...valid,
        SITE_URL: "http://localhost:3000",
        TURNSTILE_SITE_KEY: "1x00000000000000000000AA",
      }).TURNSTILE_SITE_KEY,
    ).toBe("1x00000000000000000000AA");
  });
});

describe("parseRuntimeSecrets", () => {
  it("accepts a long revalidation secret", () => {
    const secret = "r".repeat(40);
    expect(parseRuntimeSecrets({ REVALIDATE_SECRET: secret }).REVALIDATE_SECRET).toBe(secret);
  });

  it("requires a long revalidation secret", () => {
    expect(() => parseRuntimeSecrets({ REVALIDATE_SECRET: "short" })).toThrow(/REVALIDATE_SECRET/);
  });

  it("takes an optional previous secret during a rotation", () => {
    const current = "r".repeat(40);
    expect(
      parseRuntimeSecrets({ REVALIDATE_SECRET: current, REVALIDATE_SECRET_PREVIOUS: "" })
        .REVALIDATE_SECRET_PREVIOUS,
    ).toBeUndefined();
    expect(
      parseRuntimeSecrets({
        REVALIDATE_SECRET: current,
        REVALIDATE_SECRET_PREVIOUS: "p".repeat(40),
      }).REVALIDATE_SECRET_PREVIOUS,
    ).toBe("p".repeat(40));
    expect(() =>
      parseRuntimeSecrets({ REVALIDATE_SECRET: current, REVALIDATE_SECRET_PREVIOUS: current }),
    ).toThrow(/must differ/);
    expect(() =>
      parseRuntimeSecrets({ REVALIDATE_SECRET: current, REVALIDATE_SECRET_PREVIOUS: "short" }),
    ).toThrow(/REVALIDATE_SECRET_PREVIOUS/);
  });

  it("is not needed by the build-time configuration", () => {
    expect(() => parseServerEnv(valid)).not.toThrow();
    expect(() => parseRuntimeSecrets({})).toThrow(/REVALIDATE_SECRET/);
  });
});
