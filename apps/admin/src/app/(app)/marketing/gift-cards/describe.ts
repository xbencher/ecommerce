import type { Schemas } from "@/lib/admin-api";

/** Labels and states for gift cards, shared by the list and a card's page. */

export type GiftCardStatus = Schemas["GiftCardStatus"];

export const STATUS_LABEL: Record<GiftCardStatus, string> = {
  active: "Active",
  disabled: "Cancelled",
};

/** The statuses, for filters (and z.enum). */
export const STATUSES: [GiftCardStatus, ...GiftCardStatus[]] = ["active", "disabled"];

export const ENTRY_LABEL: Record<Schemas["GiftCardEntryKind"], string> = {
  issued: "Issued",
  redeemed: "Spent on an order",
  released: "Returned: order cancelled unpaid",
  restored: "Refunded to the card",
};

/** What a card's row says about it: cancelled, expired, used up, or nothing. */
export function cardState(card: Schemas["GiftCardOut"]): string | null {
  if (card.status === "disabled") return "Cancelled";
  if (card.expired) return "Expired";
  if (card.balance_minor === 0) return "Used";
  return null;
}
