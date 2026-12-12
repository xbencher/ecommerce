import { describe, expect, it } from "vitest";

import { isLive, isPagePath, isSlug } from "./editorial.ts";

describe("isPagePath", () => {
  it("accepts nested lower-case paths", () => {
    expect(isPagePath("about")).toBe(true);
    expect(isPagePath("care/silk-scarves")).toBe(true);
  });

  it("rejects anything the API would not store", () => {
    for (const path of [
      "",
      "_",
      "About",
      "care//silk",
      "/about",
      "care/",
      "a--b",
      "../etc",
      "a b",
    ]) {
      expect(isPagePath(path), path).toBe(false);
    }
    expect(isPagePath("a".repeat(201))).toBe(false);
  });
});

describe("isSlug", () => {
  it("accepts one segment only", () => {
    expect(isSlug("winter-edit")).toBe(true);
    expect(isSlug("winter/edit")).toBe(false);
    expect(isSlug("_")).toBe(false);
  });
});

describe("isLive", () => {
  const now = Date.parse("2026-12-12T12:00:00Z");

  it("treats a missing start or end as open", () => {
    expect(isLive({ starts_at: null, ends_at: null }, now)).toBe(true);
  });

  it("includes the start and excludes the end", () => {
    expect(isLive({ starts_at: "2026-12-12T12:00:00Z", ends_at: null }, now)).toBe(true);
    expect(isLive({ starts_at: null, ends_at: "2026-12-12T12:00:00Z" }, now)).toBe(false);
  });

  it("hides banners before they start and after they end", () => {
    expect(isLive({ starts_at: "2026-12-13T00:00:00Z", ends_at: null }, now)).toBe(false);
    expect(isLive({ starts_at: null, ends_at: "2026-12-01T00:00:00Z" }, now)).toBe(false);
    expect(
      isLive({ starts_at: "2026-12-01T00:00:00Z", ends_at: "2026-12-31T00:00:00Z" }, now),
    ).toBe(true);
  });
});
