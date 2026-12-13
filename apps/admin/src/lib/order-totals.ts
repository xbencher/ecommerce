import type { Schemas } from "./admin-api.ts";

type OrderAmounts = Pick<
  Schemas["OrderDetail"],
  | "subtotal_minor"
  | "discount_minor"
  | "shipping_minor"
  | "gift_wrap_minor"
  | "total_minor"
  | "gift_card_minor"
  | "igst_minor"
  | "cgst_minor"
  | "sgst_minor"
>;

/** One line of an order's totals. Amounts are never negative: a deduction is flagged instead. */
export interface TotalRow {
  readonly label: string;
  readonly amountMinor: number;
  readonly deducted: boolean;
}

const row = (label: string, amountMinor: number, deducted = false): TotalRow => ({
  label,
  amountMinor,
  deducted,
});

/** The lines staff see under an order: what was charged, how it was paid, and its GST. */
export function totalRows(order: OrderAmounts): TotalRow[] {
  const paidByCard =
    order.gift_card_minor > 0
      ? [
          row("Paid by gift card", order.gift_card_minor, true),
          row("Paid by card / UPI", order.total_minor - order.gift_card_minor),
        ]
      : [];
  const tax =
    order.igst_minor > 0
      ? [row("IGST", order.igst_minor)]
      : [row("CGST", order.cgst_minor), row("SGST", order.sgst_minor)];
  return [
    row("Subtotal", order.subtotal_minor),
    ...(order.discount_minor > 0 ? [row("Discount", order.discount_minor, true)] : []),
    row("Shipping", order.shipping_minor),
    row("Gift wrap", order.gift_wrap_minor),
    row("Total (incl. GST)", order.total_minor),
    ...paidByCard,
    ...tax,
  ];
}
