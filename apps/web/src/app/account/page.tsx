import { CSRF_FIELD, csrfToken } from "@repo/auth";
import { Button, buttonClassName } from "@repo/ui";
import type { Metadata } from "next";
import Link from "next/link";
import type { ReactNode } from "react";

import { authConfig } from "@/lib/auth";
import { currentOwner, ownerApi } from "@/lib/customization";
import { storefrontHref } from "@/lib/routes";

import { signOut } from "./actions.ts";
import { currentCustomer } from "./current-customer.ts";
import { ResendVerification } from "./resend-verification.tsx";

export const metadata: Metadata = { title: "Your account", robots: { index: false } };

const UPDATED = new Intl.DateTimeFormat("en-IN", {
  day: "numeric",
  month: "short",
  year: "numeric",
});

async function savedDesigns() {
  const owner = await currentOwner(false);
  if (owner?.signedIn !== true) return [];
  return (await ownerApi(owner).GET("/customization/designs")).data ?? [];
}

export default async function AccountPage(): Promise<ReactNode> {
  const customer = await currentCustomer();
  const designs = await savedDesigns();
  return (
    <main id="main" className="mx-auto flex max-w-2xl flex-col gap-10 px-6 py-16">
      <header className="flex flex-col gap-2">
        <p className="label-caps text-fg-muted">Your account</p>
        <h1 className="text-4xl">Welcome, {customer.full_name}</h1>
        <p className="text-fg-muted">{customer.email}</p>
      </header>
      {customer.email_verified ? null : <ResendVerification csrf={await csrfToken(authConfig)} />}
      <nav aria-label="Account" className="flex flex-wrap gap-4">
        <Link href="/account/security" className={buttonClassName({ variant: "secondary" })}>
          Password &amp; security
        </Link>
        <form action={signOut}>
          <input type="hidden" name={CSRF_FIELD} value={await csrfToken(authConfig)} />
          <Button type="submit" variant="ghost">
            Sign out
          </Button>
        </form>
      </nav>
      <section aria-labelledby="designs" className="flex flex-col gap-4">
        <h2 id="designs" className="text-2xl">
          Your designs
        </h2>
        {designs.length === 0 ? (
          <p className="text-fg-muted">
            Personalise a piece and save it here to come back to it, or share it.
          </p>
        ) : (
          <ul className="flex flex-col divide-y divide-border border-y border-border">
            {designs.map((design) => (
              <li
                key={design.id}
                className="flex flex-wrap items-baseline justify-between gap-2 py-4"
              >
                <Link
                  href={storefrontHref(`${design.product.path}/customize?design=${design.id}`)}
                  className="underline underline-offset-4"
                >
                  {design.name ?? design.product.name}
                </Link>
                <span className="text-sm text-fg-muted">
                  {design.shared ? "Shared · " : ""}
                  {UPDATED.format(new Date(design.updated_at))}
                </span>
              </li>
            ))}
          </ul>
        )}
      </section>
    </main>
  );
}
