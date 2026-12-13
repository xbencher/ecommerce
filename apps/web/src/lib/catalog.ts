import "server-only";

import { createApiClient, type components, type paths } from "@repo/api-client";
import { requestContext, serverApi } from "@repo/auth";
import { cacheLife, cacheTag } from "next/cache";

import { env } from "@/env";
import { authConfig } from "@/lib/auth";

/**
 * Storefront catalog reads. Everything except search is cached data (`"use cache"`): tagged
 * with the same tags the API invalidates (`product:<id>`, `category:<id>`, `catalog:nav`,
 * `catalog:listings`, `redirects`, `catalog`), so an admin edit reaches the page through the
 * signed revalidation webhook within seconds, and the cache life is only a backstop.
 *
 * Cached reads carry no shopper data: they go out without the shopper's IP and the API
 * rate-limits them as storefront cache fills (ADR 0012).
 */

export type Schemas = components["schemas"];
export type Navigation = Schemas["Navigation"];
export type NavCategory = Schemas["NavCategory"];
export type CategoryPage = Schemas["CategoryPage"];
export type ProductPage = Schemas["ProductPageOut"];
export type ProductCard = Schemas["ProductCard"];
export type HomePage = Schemas["HomePage"];
export type SearchPage = Schemas["SearchPage"];
export type SitemapIndex = Schemas["SitemapIndex"];
export type SitemapProducts = Schemas["SitemapProducts"];
export type RichNode = Schemas["RichNode"];
export type ProductReviews = Schemas["ProductReviews"];
/** The category listing's query string, as the API declares it. */
export type ListingQuery = NonNullable<
  paths["/catalog/categories/{slug}"]["get"]["parameters"]["query"]
>;

const NAV_TAG = "catalog:nav";
export const LISTINGS_TAG = "catalog:listings";
export const CATALOG_TAG = "catalog";

interface Outcome<T> {
  readonly data?: T;
  readonly response: Response;
}

/** Data, or null for a 404. Anything else (429, 5xx) throws: errors are never cached. */
export async function found<T>(request: Promise<Outcome<T>>): Promise<T | null> {
  const { data, response } = await request;
  if (response.status === 404) return null;
  if (data === undefined) throw new Error(`Catalog API answered ${String(response.status)}`);
  return data;
}

export async function required<T>(request: Promise<Outcome<T>>): Promise<T> {
  const data = await found(request);
  if (data === null) throw new Error("Catalog API answered 404 for a catalog-wide resource");
  return data;
}

/** The API as the storefront cache reads it: no shopper context, no redirects followed. */
export function api(): ReturnType<typeof createApiClient> {
  return createApiClient(new URL(env.API_INTERNAL_URL), { redirect: "error" });
}

/** A miss (unknown slug) is cached briefly: a product published later has no tag on it yet. */
export function missed(): null {
  cacheLife("minutes");
  return null;
}

function categoryTags(ids: Iterable<string>): string[] {
  return [...new Set(ids)].map((id) => `category:${id}`);
}

/** The category and every category below it (listings include subcategory products). */
export function subtree(nav: Navigation, rootId: string): string[] {
  const found: string[] = [rootId];
  // The array grows while it is walked: each new category's children are visited in turn.
  for (const parent of found) {
    for (const category of nav.categories) {
      if (category.parent_id === parent) found.push(category.id);
    }
  }
  return found;
}

export async function getNavigation(): Promise<Navigation> {
  "use cache";
  cacheLife("catalog");
  cacheTag(CATALOG_TAG, NAV_TAG);
  return required(api().GET("/catalog/navigation"));
}

export async function getHome(): Promise<HomePage> {
  "use cache";
  cacheLife("catalog");
  cacheTag(CATALOG_TAG, NAV_TAG, LISTINGS_TAG);
  return required(api().GET("/catalog/home"));
}

export async function getCategoryPage(
  slug: string,
  query: ListingQuery,
): Promise<CategoryPage | null> {
  "use cache";
  cacheLife("catalog");
  cacheTag(CATALOG_TAG, NAV_TAG);
  const page = await found(
    api().GET("/catalog/categories/{slug}", { params: { path: { slug }, query } }),
  );
  if (page === null) return missed();
  const nav = await getNavigation();
  cacheTag(
    ...categoryTags([
      ...subtree(nav, page.category.id),
      ...page.breadcrumbs.map((crumb) => crumb.id),
    ]),
  );
  return page;
}

export async function getProductPage(
  categorySlug: string,
  slug: string,
): Promise<ProductPage | null> {
  "use cache";
  cacheLife("catalog");
  cacheTag(CATALOG_TAG, NAV_TAG);
  const page = await found(
    api().GET("/catalog/products/{category_slug}/{slug}", {
      params: { path: { category_slug: categorySlug, slug } },
    }),
  );
  if (page === null) return missed();
  cacheTag(
    `product:${page.id}`,
    `category:${page.category.id}`,
    ...page.related.map((related) => `product:${related.id}`),
  );
  return page;
}

/** Approved reviews of a product, newest first; refreshed when one is approved or changed. */
export async function getProductReviews(
  productId: string,
  page: number,
): Promise<ProductReviews | null> {
  "use cache";
  cacheLife("catalog");
  cacheTag(CATALOG_TAG, `product:${productId}`);
  const reviews = await found(
    api().GET("/catalog/product-reviews/{product_id}", {
      params: { path: { product_id: productId }, query: { page } },
    }),
  );
  return reviews ?? missed();
}

/** Where an old storefront path moved, if it did. */
export async function getRedirect(path: string): Promise<string | null> {
  "use cache";
  cacheLife("catalog");
  cacheTag(CATALOG_TAG, "redirects");
  const target = await found(api().GET("/catalog/redirects", { params: { query: { path } } }));
  return target === null ? null : target.to_path;
}

export async function getSitemapIndex(): Promise<SitemapIndex> {
  "use cache";
  cacheLife("catalog");
  cacheTag(CATALOG_TAG, NAV_TAG, LISTINGS_TAG);
  return required(api().GET("/catalog/sitemap"));
}

export async function getSitemapProducts(page: number): Promise<SitemapProducts> {
  "use cache";
  cacheLife("catalog");
  cacheTag(CATALOG_TAG, NAV_TAG, LISTINGS_TAG);
  return required(api().GET("/catalog/sitemap/products", { params: { query: { page } } }));
}

/**
 * Search is per shopper and not cached here (the API caches results): it is sent with the
 * shopper's IP so the API's per-shopper search limit applies.
 */
export async function searchProducts(query: string, page: number): Promise<SearchPage> {
  const client = serverApi(authConfig, await requestContext());
  return required(client.GET("/catalog/search", { params: { query: { q: query, page } } }));
}
