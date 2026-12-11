import { describe, expect, it } from "vitest";

import { sitemapIndex, urlSet, xmlEscape } from "./sitemap.ts";

describe("sitemaps", () => {
  it("escapes XML metacharacters", () => {
    expect(xmlEscape(`a&b<c>"d'`)).toBe("a&amp;b&lt;c&gt;&quot;d&apos;");
  });

  it("writes an index of sitemaps", () => {
    const xml = sitemapIndex(["https://shop.example/sitemaps/pages.xml"]);
    expect(xml).toContain("<sitemapindex");
    expect(xml).toContain("<loc>https://shop.example/sitemaps/pages.xml</loc>");
  });

  it("writes URLs with last-modified dates and images", () => {
    const xml = urlSet([
      {
        loc: "https://shop.example/bandanas/noir?a=1&b=2",
        lastModified: "2026-12-01T00:00:00Z",
        images: ["https://media.example/a.jpg"],
      },
    ]);
    expect(xml).toContain("<loc>https://shop.example/bandanas/noir?a=1&amp;b=2</loc>");
    expect(xml).toContain("<lastmod>2026-12-01T00:00:00Z</lastmod>");
    expect(xml).toContain("<image:loc>https://media.example/a.jpg</image:loc>");
  });
});
