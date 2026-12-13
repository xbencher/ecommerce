"use client";

import { CsrfField, FormAlert, initialFormState } from "@repo/auth/forms";
import { Button, Checkbox, Input, Select, Textarea } from "@repo/ui";
import { useActionState, type ReactNode } from "react";

import { saveAddress } from "../manage-actions.ts";

export interface AddressValues {
  readonly id: string | null;
  readonly label: string;
  readonly full_name: string;
  readonly phone: string;
  readonly line1: string;
  readonly line2: string;
  readonly landmark: string;
  readonly city: string;
  readonly state_code: string;
  readonly postal_code: string;
  readonly delivery_instructions: string;
  readonly default_shipping: boolean;
  readonly default_billing: boolean;
}

export function AddressForm({
  csrf,
  values,
  states,
}: {
  readonly csrf: string;
  readonly values: AddressValues;
  /** Delivery states, from the server (kept out of the JavaScript bundle). */
  readonly states: readonly { readonly value: string; readonly label: string }[];
}): ReactNode {
  const [state, action, pending] = useActionState(saveAddress, initialFormState);
  return (
    <form action={action} className="flex flex-col gap-5">
      <CsrfField token={csrf} />
      <input type="hidden" name="address_id" value={values.id ?? ""} />
      <FormAlert state={state} />
      <Input
        label="Name for this address (optional)"
        name="label"
        maxLength={40}
        hint="For example Home or Office."
        defaultValue={values.label}
      />
      <Input
        label="Full name"
        name="full_name"
        autoComplete="name"
        required
        maxLength={120}
        defaultValue={values.full_name}
      />
      <Input
        label="Mobile number"
        name="phone"
        type="tel"
        autoComplete="tel-national"
        inputMode="numeric"
        hint="10 digits, for the courier."
        pattern="(\+91)?[6-9][0-9]{9}"
        required
        defaultValue={values.phone}
      />
      <Input
        label="Address"
        name="line1"
        autoComplete="address-line1"
        required
        maxLength={200}
        defaultValue={values.line1}
      />
      <Input
        label="Apartment, suite, floor (optional)"
        name="line2"
        autoComplete="address-line2"
        maxLength={200}
        defaultValue={values.line2}
      />
      <Input
        label="Landmark (optional)"
        name="landmark"
        maxLength={120}
        defaultValue={values.landmark}
      />
      <div className="grid gap-5 sm:grid-cols-2">
        <Input
          label="City"
          name="city"
          autoComplete="address-level2"
          required
          maxLength={100}
          defaultValue={values.city}
        />
        <Input
          label="PIN code"
          name="postal_code"
          autoComplete="postal-code"
          inputMode="numeric"
          pattern="[1-9][0-9]{5}"
          required
          defaultValue={values.postal_code}
        />
      </div>
      <Select
        label="State"
        name="state_code"
        autoComplete="address-level1"
        placeholder="Choose a state"
        options={states}
        defaultValue={values.state_code}
        required
      />
      <Textarea
        label="Delivery instructions (optional)"
        name="delivery_instructions"
        maxLength={500}
        rows={2}
        defaultValue={values.delivery_instructions}
      />
      <Checkbox
        label="Deliver here by default"
        name="default_shipping"
        defaultChecked={values.default_shipping}
      />
      <Checkbox
        label="Bill here by default"
        name="default_billing"
        defaultChecked={values.default_billing}
      />
      <Button type="submit" loading={pending}>
        Save address
      </Button>
    </form>
  );
}
