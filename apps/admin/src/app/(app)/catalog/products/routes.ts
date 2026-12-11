import type { Route } from "next";
import { formatMoney, isCurrencyCode } from "@repo/ui";

export const PRODUCTS: Route = "/catalog/products";

export function productPage(id: string): Route<`/catalog/products/${string}`> {
  return `/catalog/products/${id}`;
}

export function customizationPage(id: string): Route<`/catalog/products/${string}/customization`> {
  return `/catalog/products/${id}/customization`;
}

/** Product statuses as the admin sees them. */
export const STATUS_LABELS: Readonly<Record<string, string>> = {
  draft: "Draft",
  scheduled: "Scheduled",
  published: "Published",
  archived: "Archived",
};

/** GST slabs in percent; the API stores basis points. */
export const GST_SLABS: readonly number[] = [0, 3, 5, 12, 18, 28];

/** Scheduled times are entered in India Standard Time (ADR 0011). */
export const IST_OFFSET = "+05:30";

/** "2026-12-24T09:30:00Z" -> "2026-12-24T15:00", for a datetime-local input in IST. */
export function toIstInput(iso: string): string {
  const shifted = new Date(Date.parse(iso) + (5 * 60 + 30) * 60_000);
  return shifted.toISOString().slice(0, 16);
}

/** Display a stored amount; unknown currency codes fall back to rupees (the only one sold today). */
export function displayPrice(amountMinor: number, currency: string): string {
  return formatMoney({ amountMinor, currency: isCurrencyCode(currency) ? currency : "INR" });
}
