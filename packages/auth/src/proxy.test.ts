import { NextRequest, type NextResponse } from "next/server";
import { afterEach, describe, expect, it, vi } from "vitest";

import type { AuthConfig } from "./config.ts";
import { redirectTo, sessionProxy, trailingSlashRedirect } from "./proxy.ts";

const config: AuthConfig = {
  realm: "customer",
  appUrl: new URL("https://shop.example.com"),
  apiUrl: new URL("http://api:8000"),
};

const inTenMinutes = (): string => new Date(Date.now() + 600_000).toISOString();
const tokens = {
  access_token: "cat_new",
  access_expires_at: inTenMinutes(),
  refresh_token: "crt_new",
  refresh_expires_at: new Date(Date.now() + 86_400_000).toISOString(),
};

function request(cookie: string): NextRequest {
  return new NextRequest("https://shop.example.com/account", {
    headers: { cookie, "cf-connecting-ip": "203.0.113.7" },
  });
}

function stubApi(status: number, body: unknown) {
  const fetchMock = vi.fn<(input: Request) => Promise<Response>>(() =>
    Promise.resolve(
      new Response(JSON.stringify(body), {
        status,
        headers: { "Content-Type": "application/json" },
      }),
    ),
  );
  vi.stubGlobal("fetch", fetchMock);
  return fetchMock;
}

afterEach(() => {
  vi.unstubAllGlobals();
});

describe("sessionProxy", () => {
  it("issues a CSRF cookie once and leaves signed-out visitors alone", async () => {
    const fetchMock = stubApi(500, {});
    const first = await sessionProxy(config, request(""));
    expect(first.signedIn).toBe(false);
    const csrf = first.response.cookies.get("__Host-c_csrf");
    expect(csrf?.value).toMatch(/^[A-Za-z0-9_-]{43}$/);
    expect(csrf?.httpOnly).toBe(true);
    expect(csrf?.secure).toBe(true);
    const again = await sessionProxy(config, request(`__Host-c_csrf=${csrf?.value ?? ""}`));
    expect(again.response.cookies.get("__Host-c_csrf")).toBeUndefined();
    expect(fetchMock).not.toHaveBeenCalled();
  });

  it("rotates an expired access token using the refresh cookie", async () => {
    const fetchMock = stubApi(200, tokens);
    const result = await sessionProxy(config, request("__Host-c_csrf=x; __Host-c_rt=crt_old"));
    expect(result.signedIn).toBe(true);
    expect(result.response.cookies.get("__Host-c_at")?.value).toBe("cat_new");
    expect(result.response.cookies.get("__Host-c_rt")?.value).toBe("crt_new");
    // The page rendered by this request sees the new token too.
    expect(result.response.headers.get("x-middleware-request-cookie")).toContain("cat_new");
    const sent = fetchMock.mock.calls[0]?.[0];
    expect(sent?.url).toBe("http://api:8000/auth/refresh");
    expect(sent?.headers.get("X-Forwarded-For")).toBe("203.0.113.7");
    expect(await sent?.json()).toEqual({ refresh_token: "crt_old" });
  });

  it("drops the cookies when the API says the session has ended", async () => {
    stubApi(401, { code: "session_invalid", detail: "x" });
    const result = await sessionProxy(config, request("__Host-c_csrf=x; __Host-c_rt=crt_old"));
    expect(result.signedIn).toBe(false);
    expect(result.response.cookies.get("__Host-c_rt")?.value).toBe("");
  });

  it("keeps the refresh cookie when the API is unreachable", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(() => Promise.reject(new TypeError("connect ECONNREFUSED"))),
    );
    const result = await sessionProxy(config, request("__Host-c_csrf=x; __Host-c_rt=crt_old"));
    expect(result.signedIn).toBe(false);
    expect(result.response.cookies.get("__Host-c_rt")).toBeUndefined();
  });

  it("does nothing while the access cookie is still valid", async () => {
    const fetchMock = stubApi(200, tokens);
    const result = await sessionProxy(config, request("__Host-c_csrf=x; __Host-c_at=cat_live"));
    expect(result.signedIn).toBe(true);
    expect(fetchMock).not.toHaveBeenCalled();
  });
});

describe("redirects", () => {
  it("label their empty body", () => {
    const response = redirectTo(new URL("https://shop.example.com/login"), 307);
    expect(response.status).toBe(307);
    expect(response.headers.get("location")).toBe("https://shop.example.com/login");
    expect(response.headers.get("content-type")).toBe("text/plain; charset=utf-8");
  });

  it("drop trailing slashes, keeping the query", () => {
    const at = (path: string): NextResponse | null =>
      trailingSlashRedirect(new NextRequest(`https://shop.example.com${path}`));
    expect(at("/")).toBeNull();
    expect(at("/scarves")).toBeNull();
    const moved = at("/scarves/?colour=noir");
    expect(moved?.status).toBe(308);
    expect(moved?.headers.get("location")).toBe("https://shop.example.com/scarves?colour=noir");
    expect(moved?.headers.get("content-type")).toBe("text/plain; charset=utf-8");
    expect(at("/a/b//")?.headers.get("location")).toBe("https://shop.example.com/a/b");
  });
});
