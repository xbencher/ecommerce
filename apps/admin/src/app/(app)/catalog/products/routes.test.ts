import { describe, expect, it } from "vitest";

import { displayPrice, IST_OFFSET, productPage, toIstInput } from "./routes.ts";

describe("toIstInput", () => {
  it("shows a UTC instant as India Standard Time for datetime-local", () => {
    expect(toIstInput("2026-12-24T09:30:00Z")).toBe("2026-12-24T15:00");
  });

  it("crosses midnight", () => {
    expect(toIstInput("2026-12-31T20:00:00+00:00")).toBe("2027-01-01T01:30");
  });

  it("round-trips with the offset the status action appends", () => {
    const entered = toIstInput("2026-06-01T04:15:00Z");
    expect(Date.parse(`${entered}:00${IST_OFFSET}`)).toBe(Date.parse("2026-06-01T04:15:00Z"));
  });
});

describe("displayPrice", () => {
  it("formats paise as rupees", () => {
    expect(displayPrice(4_500_000, "INR")).toBe("₹45,000");
    expect(displayPrice(4_500_050, "INR")).toBe("₹45,000.50");
  });

  it("falls back to rupees for an unknown currency", () => {
    expect(displayPrice(100, "XYZ")).toBe("₹1");
  });
});

describe("productPage", () => {
  it("builds the editor path", () => {
    expect(productPage("abc")).toBe("/catalog/products/abc");
  });
});
