/**
 * Sitemaps as plain XML (sitemaps.org 0.9 with the Google image extension). Written by hand
 * rather than with `app/sitemap.ts` so that the split by type is decided at request time:
 * the number of product sitemaps depends on the catalog, which builds never read.
 */

export interface UrlEntry {
  readonly loc: string;
  readonly lastModified?: string;
  readonly images?: readonly string[];
}

const ESCAPES: Readonly<Record<string, string>> = {
  "&": "&amp;",
  "<": "&lt;",
  ">": "&gt;",
  '"': "&quot;",
  "'": "&apos;",
};

export function xmlEscape(text: string): string {
  return text.replaceAll(/[&<>"']/g, (char) => ESCAPES[char] ?? char);
}

const HEAD = '<?xml version="1.0" encoding="UTF-8"?>\n';

export function sitemapIndex(locations: readonly string[]): string {
  const items = locations.map((loc) => `<sitemap><loc>${xmlEscape(loc)}</loc></sitemap>`);
  return `${HEAD}<sitemapindex xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">${items.join("")}</sitemapindex>\n`;
}

export function urlSet(entries: readonly UrlEntry[]): string {
  const items = entries.map((entry) => {
    const modified =
      entry.lastModified === undefined ? "" : `<lastmod>${xmlEscape(entry.lastModified)}</lastmod>`;
    const images = (entry.images ?? [])
      .map((image) => `<image:image><image:loc>${xmlEscape(image)}</image:loc></image:image>`)
      .join("");
    return `<url><loc>${xmlEscape(entry.loc)}</loc>${modified}${images}</url>`;
  });
  return `${HEAD}<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9" xmlns:image="http://www.google.com/schemas/sitemap-image/1.1">${items.join("")}</urlset>\n`;
}

export function xmlResponse(body: string): Response {
  return new Response(body, {
    headers: {
      "content-type": "application/xml; charset=utf-8",
      "cache-control": "public, max-age=0, s-maxage=3600, stale-while-revalidate=86400",
    },
  });
}
