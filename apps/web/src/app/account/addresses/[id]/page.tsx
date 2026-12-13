import { csrfToken } from "@repo/auth";
import type { Metadata } from "next";
import { notFound } from "next/navigation";
import type { ReactNode } from "react";

import { customerApi, load } from "@/lib/account";
import { authConfig } from "@/lib/auth";

import { AccountShell } from "../../account-shell.tsx";
import { AddressForm } from "../address-form.tsx";
import { STATE_OPTIONS } from "../states.ts";

export const metadata: Metadata = { title: "Edit address", robots: { index: false } };

export default async function EditAddressPage({
  params,
}: {
  readonly params: Promise<{ id: string }>;
}): Promise<ReactNode> {
  const { id } = await params;
  const here = `/account/addresses/${id}`;
  const api = await customerApi(here);
  const address = (await load(here, api.GET("/account/addresses"))).find((a) => a.id === id);
  if (address === undefined) notFound();
  return (
    <AccountShell title="Edit address">
      <AddressForm
        csrf={await csrfToken(authConfig)}
        states={STATE_OPTIONS}
        values={{
          id: address.id,
          label: address.label ?? "",
          full_name: address.full_name,
          phone: address.phone.replace(/^\+91/, ""),
          line1: address.line1,
          line2: address.line2 ?? "",
          landmark: address.landmark ?? "",
          city: address.city,
          state_code: address.state_code ?? "",
          postal_code: address.postal_code,
          delivery_instructions: address.delivery_instructions ?? "",
          default_shipping: address.default_shipping,
          default_billing: address.default_billing,
        }}
      />
    </AccountShell>
  );
}
