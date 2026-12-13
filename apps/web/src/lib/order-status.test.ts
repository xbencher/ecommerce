import { describe, expect, it } from "vitest";

import { itemsLine } from "./order-status.ts";

describe("itemsLine", () => {
  it("names the pieces", () => {
    expect(itemsLine(["Stole"], 1)).toBe("Stole");
    expect(itemsLine(["Stole", "Muffler", "Bag"], 3)).toBe("Stole, Muffler and Bag (3 pieces)");
  });

  it("counts several of one piece", () => {
    expect(itemsLine(["Stole"], 3)).toBe("Stole (3 pieces)");
  });

  it("falls back to a count without names", () => {
    expect(itemsLine([], 1)).toBe("1 piece");
    expect(itemsLine([], 4)).toBe("4 pieces");
  });
});
