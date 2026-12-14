import { CSRF_FIELD, csrfToken } from "@repo/auth";
import { Button } from "@repo/ui";
import type { Metadata, Route } from "next";
import Link from "next/link";
import type { ReactNode } from "react";

import { customerApi, load } from "@/lib/account";
import { authConfig } from "@/lib/auth";
import { day, money } from "@/lib/format";
import { itemsLine, ORDER_STATUS } from "@/lib/order-status";
import { storefrontHref } from "@/lib/routes";

import { signOut } from "./actions.ts";
import { currentCustomer } from "./current-customer.ts";
import { ResendVerification } from "./resend-verification.tsx";

export const metadata: Metadata = { title: "Your account", robots: { index: false } };

const SECTIONS: readonly { href: Route; title: string; text: string }[] = [
  { href: "/account/orders", title: "Orders", text: "Progress, tracking, proofs and invoices." },
  { href: "/account/designs", title: "Designs", text: "Personalised pieces you have saved." },
  { href: "/account/addresses", title: "Addresses", text: "Where we deliver, kept for checkout." },
  { href: "/account/wishlist", title: "Wishlist", text: "Pieces you are keeping an eye on." },
  { href: "/account/reviews", title: "Reviews", text: "Tell others about pieces you received." },
  {
    href: "/account/security",
    title: "Password & security",
    text: "Password and two-step sign-in.",
  },
];

export default async function AccountPage(): Promise<ReactNode> {
  const customer = await currentCustomer();
  const api = await customerApi("/account");
  const recent = (await load("/account", api.GET("/account/orders"))).orders.slice(0, 3);
  const csrf = await csrfToken(authConfig);
  return (
    <main id="main" className="mx-auto flex max-w-4xl flex-col gap-12 px-6 py-16">
      <header className="flex flex-wrap items-end justify-between gap-4">
        <div className="flex flex-col gap-2">
          <p className="label-caps text-fg-muted">Your account</p>
          <h1 className="text-4xl">Welcome, {customer.full_name}</h1>
          <p className="text-fg-muted">{customer.email}</p>
        </div>
        <form action={signOut}>
          <input type="hidden" name={CSRF_FIELD} value={csrf} />
          <Button type="submit" variant="ghost">
            Sign out
          </Button>
        </form>
      </header>
      {customer.email_verified ? null : <ResendVerification csrf={csrf} />}
      {recent.length === 0 ? null : (
        <section aria-labelledby="recent" className="flex flex-col gap-4">
          <h2 id="recent" className="text-2xl">
            Recent orders
          </h2>
          <ul className="flex flex-col divide-y divide-border border-y border-border">
            {recent.map((order) => (
              <li
                key={order.id}
                className="flex flex-wrap items-baseline justify-between gap-2 py-4"
              >
                <Link
                  href={storefrontHref(`/orders/${order.id}`)}
                  className="underline underline-offset-4"
                >
                  Order {order.number}
                </Link>
                <span className="text-sm text-fg-muted">
                  {ORDER_STATUS[order.status]} · {itemsLine(order.item_names, order.item_count)} ·{" "}
                  {money(order.total_minor, order.currency)} · {day(order.created_at)}
                </span>
              </li>
            ))}
          </ul>
        </section>
      )}
      <nav aria-label="Account">
        <ul className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
          {SECTIONS.map((section) => (
            <li key={section.href}>
              <Link
                href={section.href}
                className="flex h-full flex-col gap-2 border border-border p-6 text-fg no-underline hover:border-fg"
              >
                <span className="font-display text-2xl uppercase">{section.title}</span>
                <span className="text-sm text-fg-muted">{section.text}</span>
              </Link>
            </li>
          ))}
        </ul>
      </nav>
    </main>
  );
}
