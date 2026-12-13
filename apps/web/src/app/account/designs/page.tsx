import { csrfToken } from "@repo/auth";
import type { Metadata } from "next";
import Link from "next/link";
import type { ReactNode } from "react";

import { authConfig } from "@/lib/auth";
import { currentOwner, ownerApi } from "@/lib/customization";
import { day } from "@/lib/format";
import { storefrontHref } from "@/lib/routes";

import { AccountShell, ActionButton } from "../account-shell.tsx";
import { deleteDesign } from "../manage-actions.ts";
import { currentCustomer } from "../current-customer.ts";

export const metadata: Metadata = { title: "Your designs", robots: { index: false } };

export default async function DesignsPage(): Promise<ReactNode> {
  await currentCustomer("/account/designs");
  const owner = await currentOwner(false);
  const designs =
    owner?.signedIn === true
      ? ((await ownerApi(owner).GET("/customization/designs")).data ?? [])
      : [];
  const csrf = await csrfToken(authConfig);
  return (
    <AccountShell
      title="Your designs"
      description="Pieces you have personalised and saved. Open one to change it or add it to your bag."
    >
      {designs.length === 0 ? (
        <p className="text-fg-muted">
          Personalise a piece and save it to come back to it, or to share it.
        </p>
      ) : (
        <ul className="flex flex-col divide-y divide-border border-y border-border">
          {designs.map((design) => (
            <li key={design.id} className="flex flex-wrap items-center justify-between gap-4 py-4">
              <div className="flex flex-col gap-1">
                <Link
                  href={storefrontHref(`${design.product.path}/customize?design=${design.id}`)}
                  className="underline underline-offset-4"
                >
                  {design.name ?? design.product.name}
                </Link>
                <span className="text-sm text-fg-muted">
                  {design.shared ? "Shared · " : ""}Saved {day(design.updated_at)}
                </span>
              </div>
              <ActionButton
                action={deleteDesign}
                csrf={csrf}
                fields={{ design_id: design.id }}
                label="Delete"
                variant="danger"
              />
            </li>
          ))}
        </ul>
      )}
    </AccountShell>
  );
}
