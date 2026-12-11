import { describe, expect, it } from "vitest";

import { listingRobots } from "./indexing.ts";

describe("listingRobots", () => {
  it.each(["f=colour:noir", "min=100", "max=100", "custom=1", "sort=price_asc", "page=2"])(
    "keeps the refined view ?%s out of the index",
    (query) => {
      expect(listingRobots(new URLSearchParams(query))).toBe("noindex, follow");
    },
  );

  it("leaves plain pages and unrelated parameters alone", () => {
    expect(listingRobots(new URLSearchParams(""))).toBeNull();
    expect(listingRobots(new URLSearchParams("utm_source=mail"))).toBeNull();
  });
});
