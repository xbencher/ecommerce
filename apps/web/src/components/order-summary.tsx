import type { components } from "@repo/api-client";
import type { ReactNode } from "react";

import { day, money } from "@/lib/format";

/** The money side of a bag or an order: one layout for the bag, checkout and order pages. */

export interface SummaryTotals {
  readonly currency: string;
  readonly subtotal_minor: number;
  readonly discount_minor: number;
  readonly shipping_minor: number;
  readonly gift_wrap_minor: number;
  readonly total_minor: number;
  readonly cgst_minor: number | null;
  readonly sgst_minor: number | null;
  readonly igst_minor: number | null;
  readonly tax_minor: number;
  /** The shipping zone that set the rate (bag and checkout quotes only). */
  readonly shipping_zone?: string | null;
  /** Paid by gift card: a payment, so the total and its GST are unchanged. */
  readonly gift_card_minor: number;
  /** What is left to pay through the payment provider. */
  readonly amount_due_minor: number;
}

export interface SummaryDelivery {
  readonly ships_by: string;
  readonly delivery_from: string;
  readonly delivery_to: string;
}

/** A bag's totals (tax nested) in the flat shape an order uses. */
export function bagTotals(totals: components["schemas"]["TotalsOut"]): SummaryTotals {
  const { tax, ...rest } = totals;
  return {
    ...rest,
    tax_minor: tax.total_minor,
    cgst_minor: tax.cgst_minor,
    sgst_minor: tax.sgst_minor,
    igst_minor: tax.igst_minor,
  };
}

function Row({
  label,
  children,
  strong = false,
}: {
  readonly label: string;
  readonly children: ReactNode;
  readonly strong?: boolean;
}): ReactNode {
  return (
    <div
      className={`flex items-baseline justify-between gap-4 ${strong ? "border-t border-border pt-2 text-xl" : ""}`}
    >
      <dt className={strong ? "label-caps" : "text-fg-muted"}>{label}</dt>
      <dd className="tabular-nums">{children}</dd>
    </div>
  );
}

export function OrderSummary({
  totals,
  delivery,
  couponCode,
  giftCardLast4 = null,
}: {
  readonly totals: SummaryTotals;
  readonly delivery: SummaryDelivery | null;
  readonly couponCode: string | null;
  /** The last four characters of the card that paid, when known (the bag and checkout). */
  readonly giftCardLast4?: string | null;
}): ReactNode {
  const { currency } = totals;
  const taxes: [string, number | null][] = [
    ["CGST", totals.cgst_minor],
    ["SGST", totals.sgst_minor],
    ["IGST", totals.igst_minor],
  ];
  const split = taxes.filter((entry): entry is [string, number] => (entry[1] ?? 0) > 0);
  return (
    <div className="flex flex-col gap-4">
      <dl className="flex flex-col gap-2">
        <Row label="Subtotal">{money(totals.subtotal_minor, currency)}</Row>
        {totals.discount_minor > 0 ? (
          <Row label={couponCode === null ? "Discount" : `Discount (${couponCode})`}>
            −{money(totals.discount_minor, currency)}
          </Row>
        ) : null}
        {totals.gift_wrap_minor > 0 ? (
          <Row label="Gift wrapping">{money(totals.gift_wrap_minor, currency)}</Row>
        ) : null}
        <Row
          label={
            typeof totals.shipping_zone === "string"
              ? `Shipping (${totals.shipping_zone})`
              : "Shipping"
          }
        >
          {totals.shipping_minor === 0 ? "Free" : money(totals.shipping_minor, currency)}
        </Row>
        <Row label="Total" strong={totals.gift_card_minor === 0}>
          {money(totals.total_minor, currency)}
        </Row>
        {totals.gift_card_minor > 0 ? (
          <>
            <Row label={giftCardLast4 === null ? "Gift card" : `Gift card (…${giftCardLast4})`}>
              −{money(totals.gift_card_minor, currency)}
            </Row>
            <Row label="To pay" strong>
              {money(totals.amount_due_minor, currency)}
            </Row>
          </>
        ) : null}
      </dl>
      <p className="text-sm text-fg-muted">
        Includes GST of {money(totals.tax_minor, currency)}
        {split.length === 0
          ? "."
          : ` (${split.map(([name, amount]) => `${name} ${money(amount, currency)}`).join(", ")}).`}
      </p>
      {delivery === null ? null : (
        <p className="text-sm">
          Ships by {day(delivery.ships_by)} · arrives {day(delivery.delivery_from)} –{" "}
          {day(delivery.delivery_to)}
        </p>
      )}
    </div>
  );
}
