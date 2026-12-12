import { formatMoney, isCurrencyCode } from "@repo/ui";

/** Display helpers shared by the bag, checkout and order pages (server and client). */

export function money(amountMinor: number, currency: string): string {
  return formatMoney({ amountMinor, currency: isCurrencyCode(currency) ? currency : "INR" });
}

const DAY = new Intl.DateTimeFormat("en-IN", {
  weekday: "short",
  day: "numeric",
  month: "short",
  timeZone: "Asia/Kolkata",
});

/** An ISO date (`2026-12-15`) or timestamp as "Tue, 15 Dec". */
export function day(iso: string): string {
  const value = iso.length === 10 ? `${iso}T12:00:00+05:30` : iso;
  return DAY.format(new Date(value));
}

const DATE = new Intl.DateTimeFormat("en-IN", {
  day: "numeric",
  month: "long",
  year: "numeric",
  timeZone: "Asia/Kolkata",
});

/** A timestamp as "15 December 2026", in India time. */
export function longDate(iso: string): string {
  return DATE.format(new Date(iso));
}
