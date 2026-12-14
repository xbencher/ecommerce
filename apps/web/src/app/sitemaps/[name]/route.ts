import { connection } from "next/server";

import { env } from "@/env";
import { getSitemapIndex, getSitemapProducts } from "@/lib/catalog";
import { getContentSitemap } from "@/lib/content";
import { absolute } from "@/lib/seo";
import { urlSet, xmlResponse, type UrlEntry } from "@/lib/sitemap";

const STATIC_PAGES = ["/", "/about", "/journal", "/faq", "/newsletter"];
const PRODUCTS = /^products-([1-9][0-9]{0,4})\.xml$/;

function entries(
  items: readonly { path: string; updated_at: string; images: string[] }[],
): UrlEntry[] {
  return items.map((item) => ({
    loc: absolute(env.SITE_URL, item.path),
    lastModified: item.updated_at,
    images: item.images,
  }));
}

export async function GET(
  _request: Request,
  { params }: { params: Promise<{ name: string }> },
): Promise<Response> {
  await connection();
  const { name } = await params;
  if (name === "pages.xml") {
    return xmlResponse(urlSet(STATIC_PAGES.map((path) => ({ loc: absolute(env.SITE_URL, path) }))));
  }
  if (name === "content.xml") {
    // Published CMS pages, journal posts and collections; noindex pages are left out by the API.
    const { links } = await getContentSitemap();
    return xmlResponse(
      urlSet(
        links.map((link) => ({
          loc: absolute(env.SITE_URL, link.path),
          lastModified: link.updated_at,
        })),
      ),
    );
  }
  if (name === "categories.xml") {
    const index = await getSitemapIndex();
    return xmlResponse(urlSet(entries(index.categories)));
  }
  const page = PRODUCTS.exec(name)?.[1];
  if (page !== undefined) {
    const index = await getSitemapIndex();
    const number = Number(page);
    if (number <= index.product_pages) {
      const products = await getSitemapProducts(number);
      return xmlResponse(urlSet(entries(products.entries)));
    }
  }
  return new Response("Not found", { status: 404 });
}
