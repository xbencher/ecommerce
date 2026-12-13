import { describe, expect, it } from "vitest";

import { contentSecurityPolicy, cspOrigin, newNonce, RAZORPAY, TURNSTILE } from "./csp.ts";

function directives(policy: string): Map<string, string[]> {
  return new Map(
    policy.split("; ").map((part) => {
      const [name = "", ...sources] = part.split(" ");
      return [name, sources];
    }),
  );
}

describe("newNonce", () => {
  it("is 128 random bits, base64, different every time", () => {
    const first = newNonce();
    expect(first).toMatch(/^[A-Za-z0-9+/]{22}==$/);
    expect(new Set(Array.from({ length: 50 }, newNonce)).size).toBe(50);
  });
});

describe("cspOrigin", () => {
  it("keeps scheme, host and port only", () => {
    expect(cspOrigin("https://media.example.com/catalog-media/a.jpg?x=1")).toBe(
      "https://media.example.com",
    );
    expect(cspOrigin("http://localhost:8333/catalog-media")).toBe("http://localhost:8333");
  });

  it("refuses non-http schemes and junk", () => {
    expect(() => cspOrigin("javascript:alert(1)")).toThrow();
    expect(() => cspOrigin("data:image/png;base64,AA")).toThrow();
    expect(() => cspOrigin("not a url")).toThrow();
  });
});

describe("contentSecurityPolicy", () => {
  it("admin: nonce + strict-dynamic, no inline scripts, no eval", () => {
    const nonce = newNonce();
    const policy = directives(
      contentSecurityPolicy({
        nonce,
        development: false,
        secureTransport: true,
        scriptOrigins: TURNSTILE.scripts,
        frameOrigins: TURNSTILE.frames,
      }),
    );
    const scripts = policy.get("script-src") ?? [];
    expect(scripts).toContain(`'nonce-${nonce}'`);
    expect(scripts).toContain("'strict-dynamic'");
    expect(scripts).not.toContain("'unsafe-inline'");
    expect(scripts).not.toContain("'unsafe-eval'");
    expect(policy.get("frame-src")).toEqual(["https://challenges.cloudflare.com"]);
    expect(policy.has("upgrade-insecure-requests")).toBe(true);
    expect(policy.get("style-src")).toEqual(["'self'", `'nonce-${nonce}'`]);
    expect(policy.get("style-src-attr")).toEqual(["'unsafe-inline'"]);
  });

  it("storefront: inline scripts allowed, but nothing else is widened", () => {
    const policy = directives(
      contentSecurityPolicy({
        nonce: null,
        development: false,
        secureTransport: false,
        scriptOrigins: [...TURNSTILE.scripts, ...RAZORPAY.scripts],
        connectOrigins: RAZORPAY.connect,
        frameOrigins: [...TURNSTILE.frames, ...RAZORPAY.frames],
        imageOrigins: ["https://media.example.com", ...RAZORPAY.images],
      }),
    );
    expect(policy.get("script-src")).toEqual([
      "'self'",
      "'unsafe-inline'",
      "https://challenges.cloudflare.com",
      "https://checkout.razorpay.com",
    ]);
    expect(policy.get("default-src")).toEqual(["'self'"]);
    // No inline <style> elements; only `style` attributes may be inline.
    expect(policy.get("style-src")).toEqual(["'self'"]);
    expect(policy.get("style-src-attr")).toEqual(["'unsafe-inline'"]);
    expect(policy.get("object-src")).toEqual(["'none'"]);
    expect(policy.get("base-uri")).toEqual(["'none'"]);
    expect(policy.get("form-action")).toEqual(["'self'"]);
    expect(policy.get("frame-ancestors")).toEqual(["'none'"]);
    expect(policy.get("img-src")).toEqual([
      "'self'",
      "data:",
      "blob:",
      "https://media.example.com",
      "https://cdn.razorpay.com",
    ]);
    expect(policy.get("connect-src")).toEqual([
      "'self'",
      "https://api.razorpay.com",
      "https://lumberjack.razorpay.com",
    ]);
    // Frames de-duplicated (checkout.razorpay.com is listed once).
    expect(policy.get("frame-src")).toEqual([
      "https://challenges.cloudflare.com",
      "https://api.razorpay.com",
      "https://checkout.razorpay.com",
    ]);
    expect(policy.has("upgrade-insecure-requests")).toBe(false);
  });

  it("no third parties: frames are refused outright", () => {
    const policy = directives(
      contentSecurityPolicy({ nonce: null, development: false, secureTransport: false }),
    );
    expect(policy.get("frame-src")).toEqual(["'none'"]);
  });

  it("development adds eval and the hot-reload socket only", () => {
    const policy = directives(
      contentSecurityPolicy({ nonce: newNonce(), development: true, secureTransport: false }),
    );
    expect(policy.get("script-src")).toContain("'unsafe-eval'");
    expect(policy.get("connect-src")).toEqual(["'self'", "ws:"]);
    expect(policy.get("style-src")).toContain("'unsafe-inline'");
  });

  it("refuses a nonce that could break out of the header", () => {
    expect(() =>
      contentSecurityPolicy({
        nonce: "abc'; script-src *",
        development: false,
        secureTransport: false,
      }),
    ).toThrow();
  });
});
