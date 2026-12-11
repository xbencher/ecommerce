import { describe, expect, it } from "vitest";

import { toPaise, toRupees } from "./money-input.ts";

describe("toPaise", () => {
  it.each([
    ["45000", 4_500_000],
    ["45,000.5", 4_500_050],
    ["0.07", 7],
    [" 12.30 ", 1230],
  ])("reads %s as %i paise", (input, paise) => {
    expect(toPaise(input)).toBe(paise);
  });

  it.each(["", "-5", "1.234", "1e3", "abc", "1.2.3"])("rejects %s", (input) => {
    expect(toPaise(input)).toBeNull();
  });
});

describe("toRupees", () => {
  it("formats paise for editing", () => {
    expect(toRupees(4_500_050)).toBe("45000.50");
    expect(toRupees(7)).toBe("0.07");
  });
});
