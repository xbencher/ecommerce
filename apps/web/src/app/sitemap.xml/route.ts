import { connection } from "next/server";

import { env } from "@/env";
import { getSitemapIndex } from "@/lib/catalog";
import { absolute } from "@/lib/seo";
import { sitemapIndex, xmlResponse } from "@/lib/sitemap";

/** The sitemap index: static pages, editorial content, categories, then products by 5,000. */
export async function GET(): Promise<Response> {
  await connection();
  const index = await getSitemapIndex();
  const names = [
    "pages",
    "content",
    "categories",
    ...Array.from({ length: index.product_pages }, (_, page) => `products-${String(page + 1)}`),
  ];
  return xmlResponse(
    sitemapIndex(names.map((name) => absolute(env.SITE_URL, `/sitemaps/${name}.xml`))),
  );
}
