import type { Schemas } from "@/lib/admin-api";
import { fromBasisPoints } from "@/lib/form-values";
import { rupees } from "@/lib/operations";

export function describeDiscount(coupon: Schemas["CouponOut"]): string {
  if (coupon.discount_type === "percentage") return `${fromBasisPoints(coupon.value)}% off`;
  if (coupon.discount_type === "fixed_amount") return `${rupees(coupon.value)} off`;
  return "Free shipping";
}
