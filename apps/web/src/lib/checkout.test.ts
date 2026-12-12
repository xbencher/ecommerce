import { readFileSync } from "node:fs";
import path from "node:path";

import { describe, expect, it } from "vitest";

import { day, money } from "./format.ts";
import { GST_STATES, isGstState } from "./gst-states.ts";

describe("GST states", () => {
  it("match the API's list exactly", () => {
    const source = readFileSync(
      path.join(import.meta.dirname, "../../../api/src/commerce_api/checkout/gst.py"),
      "utf8",
    );
    const api = [...source.matchAll(/^\s+"(\d{2})": "([^"]+)",$/gm)]
      .map((match) => `${match[1] ?? ""} ${match[2] ?? ""}`)
      .sort();
    expect(api.length).toBe(36);
    expect(GST_STATES.map((state) => `${state.code} ${state.name}`).sort()).toEqual(api);
  });

  it("are listed alphabetically for the address form", () => {
    const names = GST_STATES.map((state) => state.name);
    expect(names).toEqual([...names].sort((a, b) => a.localeCompare(b)));
  });

  it("recognise codes", () => {
    expect(isGstState("27")).toBe(true);
    expect(isGstState("25")).toBe(false);
    expect(isGstState("99")).toBe(false);
  });
});

describe("format", () => {
  it("shows rupees with Indian grouping", () => {
    expect(money(12_500_000, "INR")).toBe("₹1,25,000");
    expect(money(825_050, "INR")).toBe("₹8,250.50");
  });

  it("shows dates in India time", () => {
    expect(day("2026-12-15")).toBe("Tue, 15 Dec");
    // 20:00 UTC is already the next day in India.
    expect(day("2026-12-15T20:00:00Z")).toBe("Wed, 16 Dec");
  });
});
