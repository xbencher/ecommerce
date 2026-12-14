import { csrfToken } from "@repo/auth";
import { buttonClassName } from "@repo/ui";
import type { Metadata } from "next";
import Link from "next/link";
import type { ReactNode } from "react";

import { customerApi, load } from "@/lib/account";
import { authConfig } from "@/lib/auth";
import { storefrontHref } from "@/lib/routes";

import { AccountShell, ActionButton } from "../account-shell.tsx";
import { makeDefaultAddress, removeAddress } from "../manage-actions.ts";

export const metadata: Metadata = { title: "Your addresses", robots: { index: false } };

export default async function AddressesPage(): Promise<ReactNode> {
  const api = await customerApi("/account/addresses");
  const addresses = await load("/account/addresses", api.GET("/account/addresses"));
  const csrf = await csrfToken(authConfig);
  return (
    <AccountShell
      title="Your addresses"
      description="Your default delivery address is filled in for you at checkout."
    >
      {addresses.length >= 20 ? (
        <p className="text-fg-muted">You can keep up to 20 addresses. Remove one to add another.</p>
      ) : (
        <Link href="/account/addresses/new" className={buttonClassName({ variant: "secondary" })}>
          Add an address
        </Link>
      )}
      {addresses.length === 0 ? (
        <p className="text-fg-muted">No saved addresses yet.</p>
      ) : (
        <ul className="grid gap-4 sm:grid-cols-2">
          {addresses.map((address) => (
            <li key={address.id} className="flex flex-col gap-3 border border-border p-5">
              <div className="flex flex-wrap items-baseline justify-between gap-2">
                <span className="font-display text-xl uppercase">
                  {address.label ?? address.full_name}
                </span>
                <span className="label-caps text-fg-muted">
                  {[
                    address.default_shipping ? "Delivery" : null,
                    address.default_billing ? "Billing" : null,
                  ]
                    .filter((part) => part !== null)
                    .join(" · ")}
                </span>
              </div>
              <address className="text-sm not-italic leading-relaxed text-fg-muted">
                {address.full_name}
                <br />
                {address.line1}
                {address.line2 === null ? null : (
                  <>
                    <br />
                    {address.line2}
                  </>
                )}
                <br />
                {address.city}, {address.state} {address.postal_code}
                <br />
                {address.phone}
              </address>
              {address.state_code === null ? (
                <p className="text-sm text-error">
                  Choose the state again before using this address.
                </p>
              ) : null}
              <div className="flex flex-wrap gap-x-5">
                <Link
                  href={storefrontHref(`/account/addresses/${address.id}`)}
                  className="inline-flex min-h-11 items-center text-sm"
                >
                  Edit
                </Link>
                {address.default_shipping && address.default_billing ? null : (
                  <ActionButton
                    action={makeDefaultAddress}
                    csrf={csrf}
                    fields={{ address_id: address.id }}
                    label="Make default"
                  />
                )}
                <ActionButton
                  action={removeAddress}
                  csrf={csrf}
                  fields={{ address_id: address.id }}
                  label="Remove"
                  variant="danger"
                />
              </div>
            </li>
          ))}
        </ul>
      )}
    </AccountShell>
  );
}
