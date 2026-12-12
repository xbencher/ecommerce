import "server-only";

import { cacheLife, cacheTag } from "next/cache";

import { isLive } from "@/lib/editorial";
import {
  api,
  CATALOG_TAG,
  found,
  LISTINGS_TAG,
  missed,
  required,
  type Schemas,
} from "@/lib/catalog";

/**
 * Editorial reads for the storefront: homepage sections, banners, collections, CMS pages, the
 * journal and FAQs. Cached like the catalog and tagged with the tags the API invalidates
 * (`marketing`, `content`); anything that shows product cards is also tagged with the catalog
 * listing tags, so a price change reaches it too.
 */

export { isPagePath, isSlug } from "@/lib/editorial";

export type StorefrontContent = Schemas["StorefrontContent"];
export type PublicBanner = Schemas["PublicBanner"];
export type PublicSection = Schemas["PublicSection"];
export type CollectionPage = Schemas["CollectionPage"];
export type PublicPage = Schemas["PublicPage"];
export type JournalPage = Schemas["JournalPage"];
export type FaqList = Schemas["FaqList"];
export type ContentSitemap = Schemas["ContentSitemap"];

const MARKETING_TAG = "marketing";
const CONTENT_TAG = "content";

export async function getStorefrontContent(): Promise<StorefrontContent> {
  "use cache";
  cacheLife("catalog");
  cacheTag(MARKETING_TAG, CATALOG_TAG, LISTINGS_TAG);
  return required(api().GET("/content/storefront"));
}

/**
 * The storefront content with banners outside their schedule removed. The cached copy may be
 * up to an hour old, so the schedule is checked again for each request (call after
 * `connection()`): a sale banner disappears when the sale ends, not at the next refresh.
 */
export async function getLiveStorefront(): Promise<StorefrontContent> {
  const content = await getStorefrontContent();
  const now = Date.now();
  return {
    announcements: content.announcements.filter((banner) => isLive(banner, now)),
    sections: content.sections.filter(
      (section) => section.banner === null || isLive(section.banner, now),
    ),
  };
}

export async function getCollection(slug: string): Promise<CollectionPage | null> {
  "use cache";
  cacheLife("catalog");
  cacheTag(MARKETING_TAG, CATALOG_TAG, LISTINGS_TAG);
  const page = await found(
    api().GET("/content/collections/{slug}", { params: { path: { slug } } }),
  );
  return page ?? missed();
}

/** A published CMS page by its path below /pages, without the leading slash. */
export async function getPage(path: string): Promise<PublicPage | null> {
  "use cache";
  cacheLife("catalog");
  cacheTag(CONTENT_TAG);
  const page = await found(api().GET("/content/pages/{path}", { params: { path: { path } } }));
  return page ?? missed();
}

export async function getJournal(page: number): Promise<JournalPage> {
  "use cache";
  cacheLife("catalog");
  cacheTag(CONTENT_TAG);
  return required(api().GET("/content/journal", { params: { query: { page } } }));
}

export async function getPost(slug: string): Promise<PublicPage | null> {
  "use cache";
  cacheLife("catalog");
  cacheTag(CONTENT_TAG);
  const post = await found(api().GET("/content/journal/{slug}", { params: { path: { slug } } }));
  return post ?? missed();
}

export async function getFaqs(): Promise<FaqList> {
  "use cache";
  cacheLife("catalog");
  cacheTag(CONTENT_TAG);
  return required(api().GET("/content/faqs"));
}

export async function getContentSitemap(): Promise<ContentSitemap> {
  "use cache";
  cacheLife("catalog");
  cacheTag(CONTENT_TAG, MARKETING_TAG);
  return required(api().GET("/content/sitemap"));
}
