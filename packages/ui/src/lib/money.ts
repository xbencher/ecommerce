/** Currencies the storefront can display. Prices are always integer minor units (paise, cents). */
export const supportedCurrencies = ["INR", "USD", "EUR", "GBP", "AED"] as const;
export type CurrencyCode = (typeof supportedCurrencies)[number];

export interface Money {
  /** Integer amount in the currency's minor unit, e.g. 1250000 paise = ₹12,500. */
  readonly amountMinor: number;
  readonly currency: CurrencyCode;
}

export function isCurrencyCode(value: string): value is CurrencyCode {
  return supportedCurrencies.some((code) => code === value);
}

const DEFAULT_LOCALE = "en-IN";

function minorUnitDigits(currency: CurrencyCode, locale: string): number {
  const digits = new Intl.NumberFormat(locale, { style: "currency", currency }).resolvedOptions()
    .maximumFractionDigits;
  return digits ?? 2;
}

/**
 * Formats money for display. Whole amounts drop the decimals (₹12,500, not ₹12,500.00).
 * Throws on non-integer or negative amounts: those are bugs upstream, never display values.
 */
export function formatMoney(money: Money, locale: string = DEFAULT_LOCALE): string {
  if (!Number.isSafeInteger(money.amountMinor) || money.amountMinor < 0) {
    throw new RangeError(
      `amountMinor must be a non-negative safe integer, got ${String(money.amountMinor)}`,
    );
  }
  const digits = minorUnitDigits(money.currency, locale);
  const divisor = 10 ** digits;
  const isWhole = money.amountMinor % divisor === 0;
  return new Intl.NumberFormat(locale, {
    style: "currency",
    currency: money.currency,
    minimumFractionDigits: isWhole ? 0 : digits,
    maximumFractionDigits: digits,
  }).format(money.amountMinor / divisor);
}
