import type { components } from "@repo/api-client";

type OrderStatus = components["schemas"]["OrderStatus"];

/** How an order's status reads to the customer. */
export const ORDER_STATUS: Readonly<Record<OrderStatus, string>> = {
  pending_payment: "Awaiting payment",
  paid: "Confirmed",
  design_review: "Design review",
  in_production: "In the atelier",
  quality_check: "Final checks",
  shipped: "On its way",
  delivered: "Delivered",
  cancelled: "Cancelled",
  returned: "Returned",
  refunded: "Refunded",
};

/** The names in an order, then the number of pieces when there is more than one:
 * "Silk stole", "Silk stole and Muffler (3 pieces)". */
export function itemsLine(names: readonly string[], count: number): string {
  const pieces = count === 1 ? "1 piece" : `${String(count)} pieces`;
  const last = names[names.length - 1];
  if (last === undefined) return pieces;
  const list = names.length === 1 ? last : `${names.slice(0, -1).join(", ")} and ${last}`;
  return count > 1 ? `${list} (${pieces})` : list;
}
