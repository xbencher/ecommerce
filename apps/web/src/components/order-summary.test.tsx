import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";

import { OrderSummary, type SummaryTotals } from "./order-summary.tsx";

const TOTALS: SummaryTotals = {
  currency: "INR",
  subtotal_minor: 400_000,
  discount_minor: 0,
  shipping_minor: 49_900,
  gift_wrap_minor: 0,
  total_minor: 449_900,
  cgst_minor: null,
  sgst_minor: null,
  igst_minor: null,
  tax_minor: 48_204,
  gift_card_minor: 0,
  amount_due_minor: 449_900,
};

describe("OrderSummary", () => {
  it("names the shipping zone that set the rate", () => {
    const html = renderToStaticMarkup(
      <OrderSummary
        totals={{ ...TOTALS, shipping_zone: "North-east" }}
        delivery={null}
        couponCode={null}
      />,
    );
    expect(html).toContain("Shipping (North-east)");
  });

  it("says plain Shipping for the standard rates", () => {
    const html = renderToStaticMarkup(
      <OrderSummary
        totals={{ ...TOTALS, shipping_zone: null }}
        delivery={null}
        couponCode={null}
      />,
    );
    expect(html).toContain(">Shipping<");
    expect(html).not.toContain("Shipping (");
  });

  it("shows a gift card as a payment, with what is left to pay", () => {
    const html = renderToStaticMarkup(
      <OrderSummary
        totals={{ ...TOTALS, gift_card_minor: 100_000, amount_due_minor: 349_900 }}
        delivery={null}
        couponCode={null}
        giftCardLast4="W4NT"
      />,
    );
    expect(html).toContain("Gift card (…W4NT)");
    expect(html).toContain("To pay");
    // The total and its GST stay as they were.
    expect(html).toContain("4,499");
    expect(html).toContain("3,499");
  });

  it("has no gift card rows without a card", () => {
    const html = renderToStaticMarkup(
      <OrderSummary totals={TOTALS} delivery={null} couponCode={null} />,
    );
    expect(html).not.toContain("Gift card");
    expect(html).not.toContain("To pay");
  });
});
