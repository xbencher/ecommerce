import { describe, expect, it } from "vitest";

import { totalRows } from "./order-totals.ts";

const BASE = {
  subtotal_minor: 900_000,
  discount_minor: 0,
  shipping_minor: 25_000,
  gift_wrap_minor: 0,
  total_minor: 925_000,
  gift_card_minor: 0,
  igst_minor: 0,
  cgst_minor: 70_560,
  sgst_minor: 70_560,
};

describe("totalRows", () => {
  it("never yields a negative amount, so the price formatter never refuses one", () => {
    const rows = totalRows({ ...BASE, discount_minor: 50_000, gift_card_minor: 925_000 });
    expect(rows.every((entry) => entry.amountMinor >= 0)).toBe(true);
    expect(rows.filter((entry) => entry.deducted).map((entry) => entry.label)).toEqual([
      "Discount",
      "Paid by gift card",
    ]);
    expect(rows.find((entry) => entry.label === "Paid by card / UPI")?.amountMinor).toBe(0);
  });

  it("leaves out a discount and gift card that were not used", () => {
    const labels = totalRows(BASE).map((entry) => entry.label);
    expect(labels).not.toContain("Discount");
    expect(labels).not.toContain("Paid by gift card");
    expect(labels).toEqual(expect.arrayContaining(["CGST", "SGST"]));
  });

  it("shows IGST alone for an out-of-state order", () => {
    const labels = totalRows({ ...BASE, igst_minor: 141_120, cgst_minor: 0, sgst_minor: 0 }).map(
      (entry) => entry.label,
    );
    expect(labels).toContain("IGST");
    expect(labels).not.toContain("CGST");
  });
});
