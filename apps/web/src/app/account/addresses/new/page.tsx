import { csrfToken } from "@repo/auth";
import type { Metadata } from "next";
import type { ReactNode } from "react";

import { authConfig } from "@/lib/auth";

import { AccountShell } from "../../account-shell.tsx";
import { currentCustomer } from "../../current-customer.ts";
import { AddressForm } from "../address-form.tsx";
import { STATE_OPTIONS } from "../states.ts";

export const metadata: Metadata = { title: "Add an address", robots: { index: false } };

export default async function NewAddressPage(): Promise<ReactNode> {
  const customer = await currentCustomer("/account/addresses/new");
  return (
    <AccountShell title="Add an address">
      <AddressForm
        csrf={await csrfToken(authConfig)}
        states={STATE_OPTIONS}
        values={{
          id: null,
          label: "",
          full_name: customer.full_name,
          phone: "",
          line1: "",
          line2: "",
          landmark: "",
          city: "",
          state_code: "",
          postal_code: "",
          delivery_instructions: "",
          default_shipping: false,
          default_billing: false,
        }}
      />
    </AccountShell>
  );
}
