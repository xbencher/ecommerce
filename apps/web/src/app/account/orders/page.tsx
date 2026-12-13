import type { Metadata } from "next";
import Link from "next/link";
import type { ReactNode } from "react";

import { customerApi, load } from "@/lib/account";
import { day, money } from "@/lib/format";
import { itemsLine, ORDER_STATUS } from "@/lib/order-status";
import { storefrontHref } from "@/lib/routes";

import { AccountShell } from "../account-shell.tsx";

export const metadata: Metadata = { title: "Your orders", robots: { index: false } };

type SearchParams = Record<string, string | string[] | undefined>;

export default async function OrdersPage({
  searchParams,
}: {
  readonly searchParams: Promise<SearchParams>;
}): Promise<ReactNode> {
  const raw = (await searchParams)["cursor"];
  const cursor = typeof raw === "string" && /^[A-Za-z0-9_-]{1,200}$/.test(raw) ? raw : null;
  const here = cursor === null ? "/account/orders" : `/account/orders?cursor=${cursor}`;
  const api = await customerApi(here);
  const history = await load(here, api.GET("/account/orders", { params: { query: { cursor } } }));
  return (
    <AccountShell
      title="Your orders"
      description="Open an order for its progress, proofs, tracking and invoice."
    >
      {history.orders.length === 0 ? (
        <div className="flex flex-col items-start gap-4">
          <p className="text-fg-muted">
            {cursor === null ? "You have not placed an order yet." : "No older orders."}
          </p>
          <Link href="/">Explore the collection</Link>
        </div>
      ) : (
        <ul className="flex flex-col divide-y divide-border border-y border-border">
          {history.orders.map((order) => (
            <li key={order.id}>
              <Link
                href={storefrontHref(`/orders/${order.id}`)}
                className="flex flex-col gap-1 py-5 text-fg no-underline hover:underline"
              >
                <span className="flex flex-wrap items-baseline justify-between gap-2">
                  <span className="text-lg">Order {order.number}</span>
                  <span className="label-caps">{ORDER_STATUS[order.status]}</span>
                </span>
                <span className="text-sm text-fg-muted">
                  {itemsLine(order.item_names, order.item_count)} ·{" "}
                  {money(order.total_minor, order.currency)} ·{" "}
                  {day(order.placed_at ?? order.created_at)}
                </span>
              </Link>
            </li>
          ))}
        </ul>
      )}
      {history.next_cursor === null ? null : (
        <Link
          href={storefrontHref(`/account/orders?cursor=${history.next_cursor}`)}
          rel="next"
          className="self-end"
        >
          Older orders →
        </Link>
      )}
    </AccountShell>
  );
}
