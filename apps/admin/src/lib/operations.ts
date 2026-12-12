import type { components } from "@repo/api-client";
import { formatMoney, isCurrencyCode } from "@repo/ui";

/** Labels and formatting shared by the order, design, refund and inventory screens. */

export type OrderStatus = components["schemas"]["OrderStatus"];
export type ReviewStatus = components["schemas"]["DesignReviewStatus"];
export type RefundStatus = components["schemas"]["RefundStatus"];

export const ORDER_STATUS: Record<OrderStatus, string> = {
  pending_payment: "Awaiting payment",
  paid: "Paid",
  design_review: "Design review",
  in_production: "In production",
  quality_check: "Quality check",
  shipped: "Shipped",
  delivered: "Delivered",
  cancelled: "Cancelled",
  returned: "Returned",
  refunded: "Refunded",
};

export const MOVE_LABEL: Partial<Record<OrderStatus, string>> = {
  in_production: "Start production",
  quality_check: "Move to quality check",
  delivered: "Mark delivered",
  returned: "Record return",
  cancelled: "Cancel order",
};

export const REVIEW_STATUS: Record<ReviewStatus, string> = {
  awaiting_review: "Awaiting review",
  proof_sent: "Proof sent",
  changes_requested: "Changes requested",
  approved: "Approved",
  rejected: "Rejected",
};

export const REFUND_STATUS: Record<RefundStatus, string> = {
  requested: "Awaiting approval",
  approved: "Approved",
  rejected: "Rejected",
  processing: "Processing",
  succeeded: "Refunded",
  failed: "Failed",
};

export function rupees(amountMinor: number, currency = "INR"): string {
  return formatMoney({ amountMinor, currency: isCurrencyCode(currency) ? currency : "INR" });
}

const WHEN = new Intl.DateTimeFormat("en-IN", {
  day: "numeric",
  month: "short",
  year: "numeric",
  hour: "numeric",
  minute: "2-digit",
  timeZone: "Asia/Kolkata",
});

export function when(iso: string): string {
  return WHEN.format(new Date(iso));
}

/** One query-string value, or undefined when absent or empty. */
export function first(value: string | string[] | undefined): string | undefined {
  const single = Array.isArray(value) ? value[0] : value;
  return single === "" ? undefined : single;
}
