import { existsSync, readdirSync } from "node:fs";
import path from "node:path";

import type { components } from "@repo/api-client";
import { describe, expect, it, vi } from "vitest";

import {
  needsCheck,
  OWN_PAGES,
  OWN_ROUTES,
  ownRouteAnswer,
  PathCache,
  resolvePath,
  toAnswer,
} from "./path-status.ts";

type PathStatus = components["schemas"]["PathStatus"];

const page: PathStatus = { kind: "page", location: null, status_code: null };
const missing: PathStatus = { kind: "missing", location: null, status_code: null };
const moved: PathStatus = { kind: "redirect", location: "/scarves?x=1", status_code: 301 };

describe("needsCheck", () => {
  it("checks catalog, editorial and share paths", () => {
    for (const p of [
      "/scarves",
      "/scarves/",
      "/scarves/silk-carre",
      "/scarves/silk-carre/customize",
      "/journal/autumn-notes",
      "/collections/winter",
      "/pages/care/silk",
      "/designs/AbC_123-xyz",
    ]) {
      expect(needsCheck(p), p).toBe(true);
    }
  });

  it("skips the home page, the site's own routes, index pages and files", () => {
    for (const p of [
      "/",
      "/account/orders",
      "/checkout",
      "/orders/ord_1",
      "/api/revalidate",
      "/journal",
      "/collections",
      "/icon.svg",
      "/scarves/silk.png",
      "/scarves/opengraph-image",
      "/a/b/c/d/e/f/g",
    ]) {
      expect(needsCheck(p), p).toBe(false);
    }
  });

  it("knows every top-level folder in src/app", () => {
    const folders = readdirSync(APP, { withFileTypes: true })
      // Route folders that could be a page path (`sitemap.xml` has a dot: never checked).
      .filter((entry) => entry.isDirectory() && /^[a-z][a-z0-9-]*$/.test(entry.name))
      .map((entry) => entry.name);
    const checkedBelow = ["collections", "designs", "journal", "pages"];
    expect(new Set(folders)).toEqual(new Set([...OWN_ROUTES, ...checkedBelow]));
  });
});

const APP = path.join(import.meta.dirname, "..", "app");

/** Folder paths below `dir` (relative to src/app) that hold a page or a route handler. */
function routeFolders(dir: string): string[] {
  const here = path.relative(APP, dir).split(path.sep).join("/");
  const own = ["page.tsx", "route.ts"].some((file) => existsSync(path.join(dir, file)));
  const below = readdirSync(dir, { withFileTypes: true })
    .filter((entry) => entry.isDirectory())
    .flatMap((entry) => routeFolders(path.join(dir, entry.name)));
  return own ? [here, ...below] : below;
}

describe("ownRouteAnswer", () => {
  it("lists every page and route handler below the site's own routes", () => {
    const found = [...OWN_ROUTES].flatMap((head) => routeFolders(path.join(APP, head)));
    expect(new Set(found)).toEqual(new Set(OWN_PAGES));
  });

  it("knows the site's own pages, with or without a trailing slash", () => {
    for (const p of [
      "/account",
      "/account/",
      "/account/addresses/new",
      "/account/addresses/3f2a",
      "/orders/ord_1",
      "/orders/ord_1/invoice",
      "/orders/link/tok-123",
      "/sitemaps/products-1",
    ]) {
      expect(ownRouteAnswer(p), p).toEqual({ kind: "page" });
    }
  });

  it("answers missing for anything else below them", () => {
    for (const p of [
      "/orders",
      "/account/register",
      "/checkout/x",
      "/bag/1",
      "/api/anything",
      "/account/orders/1/2",
    ]) {
      expect(ownRouteAnswer(p), p).toEqual({ kind: "missing" });
    }
  });

  it("leaves catalog paths and files alone", () => {
    for (const p of ["/", "/scarves", "/journal/notes", "/styleguide/swatch.png"]) {
      expect(ownRouteAnswer(p), p).toBeUndefined();
    }
  });
});

describe("toAnswer", () => {
  it("maps the API's answers", () => {
    expect(toAnswer(page)).toEqual({ kind: "page" });
    expect(toAnswer(missing)).toEqual({ kind: "missing" });
    expect(toAnswer(moved)).toEqual({ kind: "redirect", location: "/scarves?x=1", status: 301 });
  });

  it("never redirects off the site", () => {
    for (const location of ["//evil.example/x", "https://evil.example/", "/\\evil.example"]) {
      expect(toAnswer({ kind: "redirect", location, status_code: 308 })).toEqual({ kind: "page" });
    }
  });
});

describe("resolvePath", () => {
  it("asks once per path while the answer is fresh, then again", async () => {
    const cache = new PathCache(10, 1000);
    const ask = vi.fn(() => Promise.resolve(missing));
    let now = 0;
    const clock = (): number => now;
    expect(await resolvePath("/nope/", cache, ask, clock)).toEqual({ kind: "missing" });
    expect(await resolvePath("/nope", cache, ask, clock)).toEqual({ kind: "missing" });
    expect(ask).toHaveBeenCalledTimes(1);
    expect(ask).toHaveBeenCalledWith("/nope");
    now = 1000;
    await resolvePath("/nope", cache, ask, clock);
    expect(ask).toHaveBeenCalledTimes(2);
  });

  it("always asks fresh for shared designs", async () => {
    const cache = new PathCache(10, 60_000);
    const ask = vi.fn(() => Promise.resolve(page));
    await resolvePath("/designs/token", cache, ask);
    await resolvePath("/designs/token", cache, ask);
    expect(ask).toHaveBeenCalledTimes(2);
  });

  it("renders the page when the API cannot answer, and remembers nothing", async () => {
    const cache = new PathCache(10, 60_000);
    const ask = vi.fn(() => Promise.resolve(null));
    expect(await resolvePath("/scarves", cache, ask)).toEqual({ kind: "page" });
    expect(cache.get("/scarves", Date.now())).toBeUndefined();
  });

  it("drops the oldest answers beyond its size", () => {
    const cache = new PathCache(2, 60_000);
    cache.set("/a", { kind: "page" }, 0);
    cache.set("/b", { kind: "page" }, 0);
    cache.set("/c", { kind: "page" }, 0);
    expect(cache.get("/a", 1)).toBeUndefined();
    expect(cache.get("/c", 1)).toEqual({ kind: "page" });
  });
});
