import { Badge, Button, Input, Select } from "@repo/ui";
import type { Metadata, Route } from "next";
import Link from "next/link";
import type { ReactNode } from "react";
import { z } from "zod";

import { EmptyState, PageHeader, Section } from "@/components/page-header";
import { adminApi, must, requirePermission } from "@/lib/admin-api";
import { first, rupees, when } from "@/lib/operations";

import { SEGMENTS, SEGMENT_KEYS } from "./segments.ts";

export const metadata: Metadata = { title: "Customers" };

const filtersSchema = z.object({
  q: z.string().trim().min(1).max(120).optional().catch(undefined),
  segment: z.enum(SEGMENT_KEYS).optional().catch(undefined),
  cursor: z.string().max(200).optional().catch(undefined),
});

interface Props {
  readonly searchParams: Promise<Record<string, string | string[] | undefined>>;
}

export default async function CustomersPage({ searchParams }: Props): Promise<ReactNode> {
  await requirePermission("customers:read");
  const raw = await searchParams;
  const filters = filtersSchema.parse({
    q: first(raw["q"]),
    segment: first(raw["segment"]),
    cursor: first(raw["cursor"]),
  });
  const result = await must(
    (await adminApi()).GET("/admin/customers", {
      params: {
        query: {
          q: filters.q ?? null,
          segment: filters.segment ?? null,
          cursor: filters.cursor ?? null,
        },
      },
    }),
  );
  function nextLink(cursor: string): Route {
    const query = new URLSearchParams();
    if (filters.q !== undefined) query.set("q", filters.q);
    if (filters.segment !== undefined) query.set("segment", filters.segment);
    query.set("cursor", cursor);
    return `/customers?${query.toString()}`;
  }
  return (
    <main id="main" className="mx-auto flex w-full max-w-6xl flex-col gap-10 px-6 py-12">
      <PageHeader
        title="Customers"
        description="Shoppers with an account, newest first. Spend is paid orders less refunds."
      />
      <search>
        <form
          method="get"
          action="/customers"
          className="grid items-end gap-4 md:grid-cols-[2fr_1fr_auto]"
        >
          <Input
            label="Name, email or phone"
            name="q"
            type="search"
            maxLength={120}
            defaultValue={filters.q ?? ""}
          />
          <Select
            label="Segment"
            name="segment"
            placeholder="Everyone"
            options={SEGMENT_KEYS.map((key) => ({ value: key, label: SEGMENTS[key] }))}
            defaultValue={filters.segment ?? ""}
          />
          <Button type="submit" variant="secondary">
            Filter
          </Button>
        </form>
      </search>
      <Section id="customers" title="Accounts">
        {result.customers.length === 0 ? (
          <EmptyState title="Nobody matches">
            <Link href="/customers">Clear the filters</Link>
          </EmptyState>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full min-w-[48rem] text-left">
              <thead className="label-caps text-fg-muted">
                <tr className="border-b border-border">
                  <th scope="col" className="py-3 pr-6 font-normal">
                    Customer
                  </th>
                  <th scope="col" className="py-3 pr-6 text-right font-normal">
                    Orders
                  </th>
                  <th scope="col" className="py-3 pr-6 text-right font-normal">
                    Spend
                  </th>
                  <th scope="col" className="py-3 pr-6 font-normal">
                    Last order
                  </th>
                  <th scope="col" className="py-3 font-normal">
                    Segments
                  </th>
                </tr>
              </thead>
              <tbody className="divide-y divide-border">
                {result.customers.map((customer) => (
                  <tr key={customer.id}>
                    <td className="py-3 pr-6">
                      <Link href={`/customers/${customer.id}`}>{customer.full_name}</Link>
                      <span className="block text-sm break-all text-fg-muted">
                        {customer.email}
                      </span>
                    </td>
                    <td className="py-3 pr-6 text-right tabular-nums">{customer.orders}</td>
                    <td className="py-3 pr-6 text-right tabular-nums">
                      {rupees(customer.net_spend_minor)}
                    </td>
                    <td className="py-3 pr-6">
                      {customer.last_order_at === null ? "—" : when(customer.last_order_at)}
                    </td>
                    <td className="py-3">
                      <ul className="flex flex-wrap gap-1">
                        {customer.segments.map((segment) => (
                          <li key={segment}>
                            <Badge tone={segment === "blocked" ? "sale" : "neutral"}>
                              {SEGMENTS[segment]}
                            </Badge>
                          </li>
                        ))}
                      </ul>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
        {result.next_cursor === null ? null : (
          <Link href={nextLink(result.next_cursor)} rel="next" className="self-end">
            Older customers →
          </Link>
        )}
      </Section>
    </main>
  );
}
