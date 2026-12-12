import { Checkbox, Input, Select, Textarea } from "@repo/ui";
import type { ReactNode } from "react";

import type { Schemas } from "@/lib/admin-api";
import { countField, fromBasisPoints, indiaTimeField } from "@/lib/form-values";
import { rupeesField, toRupees } from "@/lib/money-input";

export interface CouponFieldsProps {
  readonly coupon?: Schemas["CouponOut"];
  /** Categories the rules may name; empty when the admin cannot read categories. */
  readonly categories: readonly Schemas["CategoryOut"][];
}

function shownValue(coupon: Schemas["CouponOut"]): string {
  if (coupon.discount_type === "percentage") return fromBasisPoints(coupon.value);
  if (coupon.discount_type === "fixed_amount") return toRupees(coupon.value);
  return "";
}

/** One coupon's fields, for both the create and edit forms. */
export function CouponFields({ coupon, categories }: CouponFieldsProps): ReactNode {
  const chosen = new Set(coupon?.rules?.category_ids ?? []);
  const known = new Set(categories.map((c) => c.id));
  return (
    <>
      <div className="grid gap-4 md:grid-cols-2">
        <Input
          label="Code"
          name="code"
          maxLength={40}
          hint="Letters, numbers, - and _. Shoppers can type it in any case."
          defaultValue={coupon?.code ?? ""}
          required
        />
        <Select
          label="Discount"
          name="discount_type"
          options={[
            { value: "percentage", label: "Percentage off" },
            { value: "fixed_amount", label: "Amount off (₹)" },
            { value: "free_shipping", label: "Free shipping" },
          ]}
          defaultValue={coupon?.discount_type ?? "percentage"}
          required
        />
        <Input
          label="Value"
          name="value"
          inputMode="decimal"
          hint="Percent (e.g. 15) or rupees (e.g. 500). Leave empty for free shipping."
          defaultValue={coupon === undefined ? "" : shownValue(coupon)}
        />
        <Input
          label="Maximum discount (₹)"
          name="max_discount"
          inputMode="decimal"
          hint="Caps a percentage discount. Optional."
          defaultValue={rupeesField(coupon?.max_discount_minor)}
        />
        <Input
          label="Minimum bag subtotal (₹)"
          name="min_subtotal"
          inputMode="decimal"
          defaultValue={rupeesField(coupon?.min_subtotal_minor)}
        />
        <div />
        <Input
          label="Starts (India time)"
          name="starts_at"
          type="datetime-local"
          defaultValue={indiaTimeField(coupon?.starts_at)}
        />
        <Input
          label="Ends (India time)"
          name="ends_at"
          type="datetime-local"
          defaultValue={indiaTimeField(coupon?.ends_at)}
        />
        <Input
          label="Total uses allowed"
          name="usage_limit"
          inputMode="numeric"
          hint="Empty for unlimited."
          defaultValue={countField(coupon?.usage_limit)}
        />
        <Input
          label="Uses per customer"
          name="per_customer_limit"
          inputMode="numeric"
          hint="Empty for unlimited."
          defaultValue={countField(coupon?.per_customer_limit)}
        />
      </div>
      <Textarea
        label="Internal description"
        name="description"
        rows={2}
        maxLength={300}
        defaultValue={coupon?.description ?? ""}
      />
      {categories.length === 0 ? null : (
        <fieldset className="flex flex-col gap-2">
          <legend className="label-caps text-fg-muted">Only for these categories</legend>
          <p className="text-sm text-fg-muted">None ticked: the whole bag qualifies.</p>
          <div className="grid gap-2 sm:grid-cols-2 lg:grid-cols-3">
            {categories.map((category) => (
              <Checkbox
                key={category.id}
                label={category.name}
                name="category_ids"
                value={category.id}
                defaultChecked={chosen.has(category.id)}
              />
            ))}
          </div>
        </fieldset>
      )}
      {/* Rules this admin cannot see or edit here are kept as they are. */}
      {[...chosen]
        .filter((id) => !known.has(id))
        .map((id) => (
          <input key={id} type="hidden" name="category_ids" value={id} />
        ))}
      {(coupon?.rules?.product_ids ?? []).map((id) => (
        <input key={id} type="hidden" name="product_ids" value={id} />
      ))}
      <div className="flex flex-wrap gap-6">
        <Checkbox
          label="First order only"
          name="first_order_only"
          defaultChecked={coupon?.rules?.first_order_only ?? false}
        />
        <Checkbox label="Active" name="is_active" defaultChecked={coupon?.is_active ?? true} />
      </div>
    </>
  );
}
