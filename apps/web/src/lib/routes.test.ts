import { describe, expect, it } from "vitest";

import { afterSignIn, localPath, onSite, storefrontHref } from "./routes.ts";

describe("localPath", () => {
  it.each(["/bandanas", "/bandanas/silk-paisley-noir", "/bandanas?f=colour%3Anoir"])(
    "keeps the same-site path %s",
    (path) => {
      expect(localPath(path)).toBe(path);
    },
  );

  it.each([
    "",
    "bandanas",
    "//evil.example",
    "/\\evil.example",
    "https://evil.example/x",
    "javascript:alert(1)",
  ])("refuses %j", (path) => {
    expect(localPath(path)).toBeNull();
  });
});

describe("afterSignIn", () => {
  it("returns to a same-site page", () => {
    expect(afterSignIn("/shawls/pashmina/customize")).toBe("/shawls/pashmina/customize");
    expect(afterSignIn("/shawls/pashmina/customize?design=1")).toBe(
      "/shawls/pashmina/customize?design=1",
    );
  });

  it("never leaves the site or loops back to sign-in", () => {
    for (const bad of [
      "https://evil.test/",
      "//evil.test",
      "/\\evil.test",
      "/account/login",
      null,
      5,
    ]) {
      expect(afterSignIn(bad)).toBe("/account");
    }
  });
});

describe("storefrontHref and onSite", () => {
  it("splits a path into a link target", () => {
    expect(storefrontHref("/bandanas?page=2")).toEqual({
      pathname: "/bandanas",
      search: "?page=2",
    });
  });

  it("anchors a path on the site origin", () => {
    expect(onSite("https://shop.example", "/bandanas/noir")).toBe(
      "https://shop.example/bandanas/noir",
    );
  });
});
