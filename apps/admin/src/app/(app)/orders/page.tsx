import { Badge, Button, Input } from "@repo/ui";
import type { Metadata, Route } from "next";
import Link from "next/link";
import type { ReactNode } from "react";
import { z } from "zod";

import { EmptyState, PageHeader, Section } from "@/components/page-header";
import { adminApi, must, requirePermission } from "@/lib/admin-api";
import { first, ORDER_STATUS, rupees, when, type OrderStatus } from "@/lib/operations";

export const metadata: Metadata = { title: "Orders" };

const PAGE_SIZE = 25;
// The working queue first; payment and closed states after.
const TABS: readonly OrderStatus[] = [
  "paid",
  "design_review",
  "in_production",
  "quality_check",
  "shipped",
  "delivered",
  "cancelled",
  "returned",
  "refunded",
];

const filtersSchema = z.object({
  status: z.enum(TABS).optional().catch(undefined),
  q: z.string().trim().min(1).max(100).optional().catch(undefined),
  page: z.coerce.number().int().min(1).max(10_000).catch(1),
});

interface Props {
  readonly searchParams: Promise<Record<string, string | string[] | undefined>>;
}

export default async function OrdersPage({ searchParams }: Props): Promise<ReactNode> {
  await requirePermission("orders:read");
  const raw = await searchParams;
  const filters = filtersSchema.parse({
    status: first(raw["status"]),
    q: first(raw["q"]),
    page: first(raw["page"]) ?? 1,
  });
  const api = await adminApi();
  const result = await must(
    api.GET("/admin/orders", {
      params: {
        query: {
          status: filters.status ?? null,
          q: filters.q ?? null,
          page: filters.page,
          page_size: PAGE_SIZE,
        },
      },
    }),
  );
  const pages = Math.max(1, Math.ceil(result.total / PAGE_SIZE));

  function link(status: OrderStatus | undefined, page = 1): Route {
    const query = new URLSearchParams();
    if (status !== undefined) query.set("status", status);
    if (filters.q !== undefined) query.set("q", filters.q);
    if (page > 1) query.set("page", String(page));
    const qs = query.toString();
    return qs === "" ? "/orders" : `/orders?${qs}`;
  }

  return (
    <main id="main" className="mx-auto flex w-full max-w-6xl flex-col gap-10 px-6 py-12">
      <PageHeader
        title="Orders"
        description={`${String(result.total)} ${result.total === 1 ? "order" : "orders"}`}
      />
      <nav aria-label="Order status">
        <ul className="flex flex-wrap gap-x-5 gap-y-2">
          <li>
            <Link
              href={link(undefined)}
              aria-current={filters.status === undefined ? "page" : undefined}
              className="aria-[current=page]:underline aria-[current=page]:underline-offset-4"
            >
              All
            </Link>
          </li>
          {TABS.map((status) => (
            <li key={status}>
              <Link
                href={link(status)}
                aria-current={filters.status === status ? "page" : undefined}
                className="aria-[current=page]:underline aria-[current=page]:underline-offset-4"
              >
                {ORDER_STATUS[status]}{" "}
                <span className="text-fg-muted tabular-nums">{result.counts[status] ?? 0}</span>
              </Link>
            </li>
          ))}
        </ul>
      </nav>
      <search>
        <form
          method="get"
          action="/orders"
          className="grid items-end gap-4 md:grid-cols-[1fr_auto]"
        >
          {filters.status === undefined ? null : (
            <input type="hidden" name="status" value={filters.status} />
          )}
          <Input
            label="Order number, email or name"
            name="q"
            type="search"
            maxLength={100}
            defaultValue={filters.q ?? ""}
          />
          <Button type="submit" variant="secondary">
            Search
          </Button>
        </form>
      </search>
      <Section id="results" title="Results">
        {result.items.length === 0 ? (
          <EmptyState title="No orders here">
            <p className="text-fg-muted">Orders appear once the customer has paid.</p>
          </EmptyState>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full min-w-[44rem] text-left">
              <thead className="label-caps text-fg-muted">
                <tr className="border-b border-border">
                  <th scope="col" className="py-3 pr-6 font-normal">
                    Order
                  </th>
                  <th scope="col" className="py-3 pr-6 font-normal">
                    Customer
                  </th>
                  <th scope="col" className="py-3 pr-6 font-normal">
                    Placed
                  </th>
                  <th scope="col" className="py-3 pr-6 font-normal">
                    Total
                  </th>
                  <th scope="col" className="py-3 font-normal">
                    Status
                  </th>
                </tr>
              </thead>
              <tbody className="divide-y divide-border">
                {result.items.map((order) => (
                  <tr key={order.id}>
                    <td className="py-3 pr-6">
                      <Link href={`/orders/${order.id}`}>#{order.number}</Link>
                      <span className="block text-sm text-fg-muted">
                        {order.items} {order.items === 1 ? "piece" : "pieces"}
                        {order.customised ? " · customised" : ""}
                      </span>
                    </td>
                    <td className="py-3 pr-6">
                      {order.customer_name}
                      <span className="block text-sm text-fg-muted">{order.email}</span>
                    </td>
                    <td className="py-3 pr-6 text-sm">
                      {when(order.placed_at ?? order.created_at)}
                    </td>
                    <td className="py-3 pr-6 tabular-nums">
                      {rupees(order.total_minor, order.currency)}
                    </td>
                    <td className="py-3">
                      <Badge tone={order.status === "cancelled" ? "sale" : "neutral"}>
                        {ORDER_STATUS[order.status]}
                      </Badge>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
        {pages > 1 ? (
          <nav aria-label="Pages" className="flex items-center justify-between gap-4">
            {filters.page > 1 ? (
              <Link href={link(filters.status, filters.page - 1)} rel="prev">
                ← Previous
              </Link>
            ) : (
              <span />
            )}
            <span className="text-fg-muted">
              Page {filters.page} of {pages}
            </span>
            {filters.page < pages ? (
              <Link href={link(filters.status, filters.page + 1)} rel="next">
                Next →
              </Link>
            ) : (
              <span />
            )}
          </nav>
        ) : null}
      </Section>
    </main>
  );
}
