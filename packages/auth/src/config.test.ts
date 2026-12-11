import { describe, expect, it } from "vitest";

import { clientContextFrom, forwardedHeaders } from "./client-context.ts";
import { cookieNames, cookieOptions, secondsUntil } from "./config.ts";
import { errorCode, errorMessage, isApiErrorBody } from "./errors.ts";

const https = new URL("https://shop.example.com");
const http = new URL("http://localhost:3000");

describe("cookies", () => {
  it("uses __Host- names over https and realm-scoped names everywhere", () => {
    expect(cookieNames({ realm: "customer", appUrl: https })).toEqual({
      access: "__Host-c_at",
      refresh: "__Host-c_rt",
      csrf: "__Host-c_csrf",
      pending: "__Host-c_pending",
    });
    expect(cookieNames({ realm: "admin", appUrl: http }).access).toBe("a_at");
  });

  it("is httpOnly, Lax and Secure exactly when the app is https", () => {
    expect(cookieOptions(https, 60)).toEqual({
      httpOnly: true,
      secure: true,
      sameSite: "lax",
      path: "/",
      maxAge: 60,
    });
    expect(cookieOptions(http).secure).toBe(false);
    expect(cookieOptions(http, -5).maxAge).toBe(0);
  });

  it("computes seconds until an ISO timestamp", () => {
    const now = new Date("2026-01-01T00:00:00Z");
    expect(secondsUntil("2026-01-01T00:10:00Z", now)).toBe(600);
  });
});

describe("client context", () => {
  const headers = (values: Record<string, string>): Headers => new Headers(values);

  it("prefers CF-Connecting-IP and validates it", () => {
    const ctx = clientContextFrom(
      headers({
        "cf-connecting-ip": "203.0.113.7",
        "x-forwarded-for": "198.51.100.1, 10.0.0.1",
        "user-agent": "Mozilla/5.0",
        "x-request-id": "abcd1234-ef",
      }),
    );
    expect(ctx).toEqual({ ip: "203.0.113.7", userAgent: "Mozilla/5.0", requestId: "abcd1234-ef" });
    expect(forwardedHeaders(ctx)).toEqual({
      "X-Forwarded-For": "203.0.113.7",
      "User-Agent": "Mozilla/5.0",
      "X-Request-ID": "abcd1234-ef",
    });
  });

  it("falls back to the first X-Forwarded-For hop and drops junk", () => {
    expect(clientContextFrom(headers({ "x-forwarded-for": "2001:db8::1, 10.0.0.1" })).ip).toBe(
      "2001:db8::1",
    );
    const junk = clientContextFrom(headers({ "cf-connecting-ip": "evil", "x-request-id": "<x>" }));
    expect(junk.ip).toBeUndefined();
    expect(junk.requestId).toBeUndefined();
    expect(forwardedHeaders(junk)).toEqual({});
  });
});

describe("errors", () => {
  it("shows API messages and hides anything else", () => {
    const body = { code: "invalid_credentials", detail: "Email or password is incorrect." };
    expect(isApiErrorBody(body)).toBe(true);
    expect(errorMessage(body)).toBe("Email or password is incorrect.");
    expect(errorCode(body)).toBe("invalid_credentials");
    expect(errorMessage({ detail: [{ msg: "x" }] })).toBe(
      "Something went wrong. Please try again.",
    );
    expect(errorCode(undefined)).toBeUndefined();
  });
});
