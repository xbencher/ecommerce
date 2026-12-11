import { CSRF_FIELD, csrfToken } from "@repo/auth";
import { Button, buttonClassName } from "@repo/ui";
import type { Metadata } from "next";
import Link from "next/link";
import type { ReactNode } from "react";

import { authConfig } from "@/lib/auth";

import { signOut } from "./actions.ts";
import { currentCustomer } from "./current-customer.ts";

export const metadata: Metadata = { title: "Your account", robots: { index: false } };

export default async function AccountPage(): Promise<ReactNode> {
  const customer = await currentCustomer();
  return (
    <main id="main" className="mx-auto flex max-w-2xl flex-col gap-10 px-6 py-16">
      <header className="flex flex-col gap-2">
        <p className="label-caps text-fg-muted">Your account</p>
        <h1 className="text-4xl">Welcome, {customer.full_name}</h1>
        <p className="text-fg-muted">{customer.email}</p>
      </header>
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
    </main>
  );
}
