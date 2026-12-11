/**
 * Listing views narrowed by the query string (filters, price, sorting, later pages) are not
 * landing pages. They are kept out of the index with an `X-Robots-Tag` header set by the
 * proxy rather than in page metadata, so each category's metadata depends on its slug alone
 * and is rendered into the cached <head> (ADR 0012). Links are still followed.
 */
const LISTING_PARAMS = ["f", "min", "max", "custom", "sort", "page"];

export function listingRobots(search: URLSearchParams): string | null {
  return LISTING_PARAMS.some((name) => search.has(name)) ? "noindex, follow" : null;
}
