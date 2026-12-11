import { describe, expect, it } from "vitest";

import { apiQuery, isRefined, listingHref, parseListing } from "./listing.ts";

describe("parseListing", () => {
  it("reads every listing parameter", () => {
    const listing = parseListing({
      f: ["material:silk", "colour:noir"],
      min: "500",
      max: "20000",
      custom: "1",
      sort: "price_asc",
      page: "3",
    });
    expect(listing).toEqual({
      filters: ["colour:noir", "material:silk"],
      min: 500,
      max: 20_000,
      customizable: true,
      sort: "price_asc",
      page: 3,
    });
  });

  it("drops anything that does not validate instead of failing the page", () => {
    const listing = parseListing({
      f: ["colour:noir", "Colour:Noir", "colour", "x:y;drop table", "colour:noir"],
      min: "-5",
      max: "lots",
      custom: "yes",
      sort: "random",
      page: "0",
    });
    expect(listing).toEqual({
      filters: ["colour:noir"],
      min: null,
      max: null,
      customizable: false,
      sort: "newest",
      page: 1,
    });
  });

  it("caps the number of filters", () => {
    const codes = Array.from({ length: 30 }, (_, index) => `colour:c${String(index)}`);
    expect(parseListing({ f: codes }).filters).toHaveLength(20);
  });
});

describe("apiQuery", () => {
  it("sends prices in paise and leaves out what is unset", () => {
    expect(apiQuery(parseListing({ min: "50", custom: "1" }))).toEqual({
      page: 1,
      f: [],
      sort: "newest",
      price_min: 5000,
      customizable: true,
    });
  });
});

describe("isRefined and listingHref", () => {
  const listing = parseListing({ f: "colour:noir", sort: "price_desc", page: "2" });

  it("treats filters and sorting as refinements but not paging", () => {
    expect(isRefined(listing)).toBe(true);
    expect(isRefined(parseListing({ page: "4" }))).toBe(false);
  });

  it("builds canonical query strings and resets the page on change", () => {
    expect(listingHref("/bandanas", listing)).toBe("/bandanas?f=colour%3Anoir&sort=price_desc");
    expect(listingHref("/bandanas", listing, { page: 3 })).toBe(
      "/bandanas?f=colour%3Anoir&sort=price_desc&page=3",
    );
    expect(listingHref("/bandanas", listing, { filters: [], sort: "newest" })).toBe("/bandanas");
  });
});
