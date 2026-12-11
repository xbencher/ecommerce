import { z } from "zod";

import type { ListingQuery } from "./catalog.ts";

/**
 * The category listing's URL: `?f=colour:noir&f=material:silk&min=5000&max=20000&custom=1
 * &sort=price_asc&page=2`. Prices are whole rupees here and paise for the API. Anything that
 * does not validate is dropped, so a mangled or stale URL still shows the category.
 */

export type SearchParams = Readonly<Record<string, string | string[] | undefined>>;

export const SORTS = {
  newest: "Newest",
  price_asc: "Price: low to high",
  price_desc: "Price: high to low",
} satisfies Record<string, string>;

type Sort = keyof typeof SORTS;

const MAX_FILTERS = 20;
const MAX_RUPEES = 100_000_000;
const filterCode = /^[a-z][a-z0-9_]*:[a-z0-9]+(-[a-z0-9]+)*$/;

const rupees = z.coerce.number().int().min(0).max(MAX_RUPEES);
const sortSchema = z.enum(["newest", "price_asc", "price_desc"]);

export interface Listing {
  readonly filters: readonly string[];
  readonly min: number | null;
  readonly max: number | null;
  readonly customizable: boolean;
  readonly sort: Sort;
  readonly page: number;
}

function all(value: string | string[] | undefined): string[] {
  if (value === undefined) return [];
  return Array.isArray(value) ? value : [value];
}

function one(value: string | string[] | undefined): string | undefined {
  return all(value)[0];
}

function optionalRupees(value: string | undefined): number | null {
  if (value === undefined || value.trim() === "") return null;
  const parsed = rupees.safeParse(value);
  return parsed.success ? parsed.data : null;
}

export function parseListing(params: SearchParams): Listing {
  const filters = [...new Set(all(params["f"]).filter((code) => filterCode.test(code)))]
    .sort()
    .slice(0, MAX_FILTERS);
  const sort = sortSchema.safeParse(one(params["sort"]));
  const page = z.coerce.number().int().min(1).max(500).safeParse(one(params["page"]));
  return {
    filters,
    min: optionalRupees(one(params["min"])),
    max: optionalRupees(one(params["max"])),
    customizable: one(params["custom"]) === "1",
    sort: sort.success ? sort.data : "newest",
    page: page.success ? page.data : 1,
  };
}

/** What the API is asked for. */
export function apiQuery(listing: Listing): ListingQuery {
  return {
    page: listing.page,
    f: [...listing.filters],
    sort: listing.sort,
    ...(listing.min === null ? {} : { price_min: listing.min * 100 }),
    ...(listing.max === null ? {} : { price_max: listing.max * 100 }),
    ...(listing.customizable ? { customizable: true } : {}),
  };
}

/** Narrowed views (filters, sorting) are not separate pages for search engines. */
export function isRefined(listing: Listing): boolean {
  return (
    listing.filters.length > 0 ||
    listing.min !== null ||
    listing.max !== null ||
    listing.customizable ||
    listing.sort !== "newest"
  );
}

/** A listing URL with some of its state replaced; page resets unless given. */
export function listingHref(
  path: string,
  listing: Listing,
  changes: Partial<Listing> = {},
): string {
  const next: Listing = { ...listing, page: 1, ...changes };
  const query = new URLSearchParams();
  for (const code of next.filters) query.append("f", code);
  if (next.min !== null) query.set("min", String(next.min));
  if (next.max !== null) query.set("max", String(next.max));
  if (next.customizable) query.set("custom", "1");
  if (next.sort !== "newest") query.set("sort", next.sort);
  if (next.page > 1) query.set("page", String(next.page));
  const text = query.toString();
  return text === "" ? path : `${path}?${text}`;
}
