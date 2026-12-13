import { z } from "zod";

/**
 * The bag's one code field takes gift cards and offer codes. These say which a typed code
 * could be; the API decides whether it is one.
 */

/** Shaped like a gift card: 16 letters and digits in any grouping (the API checks the rest). */
export const giftCardCode = z
  .string()
  .transform((raw) => raw.toUpperCase().replaceAll(/[\s-]/g, ""))
  .pipe(z.string().regex(/^[0-9A-Z]{16}$/));

/** Shaped like an offer code. */
export const couponCode = z
  .string()
  .trim()
  .regex(/^[A-Za-z0-9][A-Za-z0-9_-]{2,39}$/);
