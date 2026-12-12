import { csrfToken } from "@repo/auth";
import { Badge, Button, Checkbox, Input, Select } from "@repo/ui";
import type { Metadata, Route } from "next";
import Link from "next/link";
import type { ReactNode } from "react";
import { z } from "zod";

import { ActionForm } from "@/components/action-form";
import { EmptyState, PageHeader, Section } from "@/components/page-header";
import { adminApi, can, must, requirePermission } from "@/lib/admin-api";
import { authConfig } from "@/lib/auth";
import { first } from "@/lib/operations";

import { createMaterial } from "./actions.ts";

export const metadata: Metadata = { title: "Inventory" };

const PAGE_SIZE = 50;
const UNITS = [
  { value: "meter", label: "Metres" },
  { value: "square_meter", label: "Square metres" },
  { value: "gram", label: "Grams" },
  { value: "piece", label: "Pieces" },
];
const filtersSchema = z.object({
  kind: z.enum(["variant", "material"]).optional().catch(undefined),
  low: z.literal("1").optional().catch(undefined),
  q: z.string().trim().min(1).max(100).optional().catch(undefined),
  page: z.coerce.number().int().min(1).max(10_000).catch(1),
});

interface Props {
  readonly searchParams: Promise<Record<string, string | string[] | undefined>>;
}

export default async function InventoryPage({ searchParams }: Props): Promise<ReactNode> {
  const profile = await requirePermission("inventory:read");
  const raw = await searchParams;
  const filters = filtersSchema.parse({
    kind: first(raw["kind"]),
    low: first(raw["low"]),
    q: first(raw["q"]),
    page: first(raw["page"]),
  });
  const result = await must(
    (await adminApi()).GET("/admin/inventory", {
      params: {
        query: {
          kind: filters.kind ?? null,
          low: filters.low === "1",
          q: filters.q ?? null,
          page: filters.page,
          page_size: PAGE_SIZE,
        },
      },
    }),
  );
  const pages = Math.max(1, Math.ceil(result.total / PAGE_SIZE));
  function pageLink(page: number): Route {
    const query = new URLSearchParams();
    if (filters.kind !== undefined) query.set("kind", filters.kind);
    if (filters.low !== undefined) query.set("low", "1");
    if (filters.q !== undefined) query.set("q", filters.q);
    query.set("page", String(page));
    return `/inventory?${query.toString()}`;
  }
  return (
    <main id="main" className="mx-auto flex w-full max-w-6xl flex-col gap-10 px-6 py-12">
      <PageHeader
        title="Inventory"
        description="Finished pieces and raw materials. Sales and production are recorded automatically."
      />
      <search>
        <form
          method="get"
          action="/inventory"
          className="grid items-end gap-4 md:grid-cols-[2fr_1fr_auto_auto]"
        >
          <Input
            label="Search"
            name="q"
            type="search"
            maxLength={100}
            defaultValue={filters.q ?? ""}
          />
          <Select
            label="Kind"
            name="kind"
            placeholder="Everything"
            options={[
              { value: "variant", label: "Finished pieces" },
              { value: "material", label: "Raw materials" },
            ]}
            defaultValue={filters.kind ?? ""}
          />
          <Checkbox
            label="Low stock only"
            name="low"
            value="1"
            defaultChecked={filters.low === "1"}
          />
          <Button type="submit" variant="secondary">
            Filter
          </Button>
        </form>
      </search>
      <Section id="stock" title="Stock">
        {result.items.length === 0 ? (
          <EmptyState title="Nothing matches">
            <p className="text-fg-muted">
              <Link href="/inventory">Clear the filters</Link>
            </p>
          </EmptyState>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full min-w-[44rem] text-left">
              <thead className="label-caps text-fg-muted">
                <tr className="border-b border-border">
                  <th scope="col" className="py-3 pr-6 font-normal">
                    Item
                  </th>
                  <th scope="col" className="py-3 pr-6 text-right font-normal">
                    On hand
                  </th>
                  <th scope="col" className="py-3 pr-6 text-right font-normal">
                    Held for orders
                  </th>
                  <th scope="col" className="py-3 pr-6 text-right font-normal">
                    Available
                  </th>
                  <th scope="col" className="py-3 font-normal">
                    <span className="sr-only">Level</span>
                  </th>
                </tr>
              </thead>
              <tbody className="divide-y divide-border">
                {result.items.map((item) => (
                  <tr key={item.id}>
                    <td className="py-3 pr-6">
                      <Link href={`/inventory/${item.id}`}>{item.name}</Link>
                      <span className="block text-sm text-fg-muted">
                        {item.code}
                        {item.detail === null ? "" : ` · ${item.detail}`}
                      </span>
                    </td>
                    <td className="py-3 pr-6 text-right tabular-nums">
                      {item.on_hand} {item.unit}
                    </td>
                    <td className="py-3 pr-6 text-right tabular-nums">{item.reserved}</td>
                    <td className="py-3 pr-6 text-right tabular-nums">{item.available}</td>
                    <td className="py-3">{item.low ? <Badge tone="sale">Low</Badge> : null}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
        {pages > 1 ? (
          <nav aria-label="Pages" className="flex items-center justify-between gap-4">
            {filters.page > 1 ? (
              <Link href={pageLink(filters.page - 1)} rel="prev">
                ← Previous
              </Link>
            ) : (
              <span />
            )}
            <span className="text-fg-muted">
              Page {filters.page} of {pages}
            </span>
            {filters.page < pages ? (
              <Link href={pageLink(filters.page + 1)} rel="next">
                Next →
              </Link>
            ) : (
              <span />
            )}
          </nav>
        ) : null}
      </Section>
      {can(profile, "inventory:configure") ? (
        <Section
          id="new-material"
          title="Add a raw material"
          description="Fabric, thread, packaging: anything production consumes."
        >
          <ActionForm
            action={createMaterial}
            csrf={await csrfToken(authConfig)}
            submitLabel="Add material"
            className="grid gap-4 md:grid-cols-2"
            resetOnSuccess
          >
            <Input label="Code" name="code" maxLength={64} hint="e.g. silk-twill-ivory" required />
            <Input label="Name" name="name" maxLength={120} required />
            <Select label="Unit" name="unit" options={UNITS} required />
            <Input
              label="Low-stock level"
              name="low_stock_threshold"
              inputMode="numeric"
              defaultValue="0"
              required
            />
          </ActionForm>
        </Section>
      ) : null}
    </main>
  );
}
