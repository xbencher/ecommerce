import { describe, expect, it } from "vitest";

import { formatMoney, isCurrencyCode } from "./money.ts";

describe("formatMoney", () => {
  it("formats paise as rupees with Indian grouping and drops whole decimals", () => {
    expect(formatMoney({ amountMinor: 1_250_000, currency: "INR" })).toBe("₹12,500");
    expect(formatMoney({ amountMinor: 1_250_000_000, currency: "INR" })).toBe("₹1,25,00,000");
  });

  it("keeps decimals for fractional amounts", () => {
    expect(formatMoney({ amountMinor: 1_250_050, currency: "INR" })).toBe("₹12,500.50");
  });

  it("formats other currencies and locales", () => {
    expect(formatMoney({ amountMinor: 19_900, currency: "USD" }, "en-US")).toBe("$199");
    expect(formatMoney({ amountMinor: 0, currency: "GBP" }, "en-GB")).toBe("£0");
  });

  it.each([-1, 1.5, Number.NaN, Number.MAX_SAFE_INTEGER + 1])("rejects %s", (amountMinor) => {
    expect(() => formatMoney({ amountMinor, currency: "INR" })).toThrow(RangeError);
  });
});

describe("isCurrencyCode", () => {
  it("accepts supported codes only", () => {
    expect(isCurrencyCode("INR")).toBe(true);
    expect(isCurrencyCode("inr")).toBe(false);
    expect(isCurrencyCode("XYZ")).toBe(false);
  });
});
