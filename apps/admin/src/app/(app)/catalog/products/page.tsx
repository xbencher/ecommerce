import { Badge, Button, Input, Select } from "@repo/ui";
import type { Metadata, Route } from "next";
import Link from "next/link";
import type { ReactNode } from "react";
import { z } from "zod";

import { EmptyState, PageHeader, Section } from "@/components/page-header";
import { Thumbnail } from "@/components/thumbnail";
import { adminApi, can, must, requirePermission } from "@/lib/admin-api";
import { flattenTree } from "@/lib/category-tree";

import { displayPrice, PRODUCTS, STATUS_LABELS } from "./routes.ts";

export const metadata: Metadata = { title: "Products" };

const PAGE_SIZE = 25;

/** Bad query strings fall back to the unfiltered list rather than erroring. */
const filtersSchema = z.object({
  q: z.string().trim().min(1).max(100).optional().catch(undefined),
  category: z.uuid().optional().catch(undefined),
  status: z.enum(["draft", "scheduled", "published", "archived"]).optional().catch(undefined),
  page: z.coerce.number().int().min(1).max(10_000).catch(1),
});

interface Props {
  readonly searchParams: Promise<Record<string, string | string[] | undefined>>;
}

function first(value: string | string[] | undefined): string | undefined {
  const single = Array.isArray(value) ? value[0] : value;
  return single === "" ? undefined : single;
}

export default async function ProductsPage({ searchParams }: Props): Promise<ReactNode> {
  const profile = await requirePermission("products:read");
  const raw = await searchParams;
  const filters = filtersSchema.parse({
    q: first(raw["q"]),
    category: first(raw["category"]),
    status: first(raw["status"]),
    page: first(raw["page"]) ?? 1,
  });
  const api = await adminApi();
  const [result, categories] = await Promise.all([
    must(
      api.GET("/admin/catalog/products", {
        params: {
          query: {
            q: filters.q ?? null,
            category_id: filters.category ?? null,
            status: filters.status ?? null,
            page: filters.page,
            page_size: PAGE_SIZE,
          },
        },
      }),
    ),
    must(api.GET("/admin/catalog/categories")),
  ]);
  const pages = Math.max(1, Math.ceil(result.total / PAGE_SIZE));
  const filtered =
    filters.q !== undefined || filters.category !== undefined || filters.status !== undefined;

  function pageLink(page: number): Route {
    const query = new URLSearchParams();
    if (filters.q !== undefined) query.set("q", filters.q);
    if (filters.category !== undefined) query.set("category", filters.category);
    if (filters.status !== undefined) query.set("status", filters.status);
    query.set("page", String(page));
    return `/catalog/products?${query.toString()}`;
  }

  return (
    <main id="main" className="mx-auto flex w-full max-w-6xl flex-col gap-10 px-6 py-12">
      <PageHeader
        title="Products"
        description={`${String(result.total)} ${result.total === 1 ? "product" : "products"}${filtered ? " match the filters" : ""}`}
        actions={
          can(profile, "products:create") ? (
            <Link
              href="/catalog/products/new"
              className="inline-flex min-h-11 items-center border border-fg bg-fg px-6 text-bg"
            >
              New product
            </Link>
          ) : null
        }
      />

      <search>
        <form
          method="get"
          action={PRODUCTS}
          className="grid items-end gap-4 md:grid-cols-[2fr_1fr_1fr_auto]"
        >
          <Input
            label="Search"
            name="q"
            type="search"
            maxLength={100}
            defaultValue={filters.q ?? ""}
          />
          <Select
            label="Category"
            name="category"
            placeholder="All categories"
            options={flattenTree(categories).map(({ item, trail }) => ({
              value: item.id,
              label: trail,
            }))}
            defaultValue={filters.category ?? ""}
          />
          <Select
            label="Status"
            name="status"
            placeholder="Any status"
            options={Object.entries(STATUS_LABELS).map(([value, label]) => ({ value, label }))}
            defaultValue={filters.status ?? ""}
          />
          <Button type="submit" variant="secondary">
            Filter
          </Button>
        </form>
      </search>

      <Section id="results" title="Results">
        {result.items.length === 0 ? (
          <EmptyState title={filtered ? "Nothing matches" : "No products yet"}>
            <p className="text-fg-muted">
              {filtered ? (
                <Link href={PRODUCTS}>Clear the filters</Link>
              ) : (
                "Create a category first, then add products to it."
              )}
            </p>
          </EmptyState>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full min-w-[40rem] text-left">
              <thead className="label-caps text-fg-muted">
                <tr className="border-b border-border">
                  <th scope="col" className="py-3 pr-4 font-normal">
                    <span className="sr-only">Image</span>
                  </th>
                  <th scope="col" className="py-3 pr-6 font-normal">
                    Product
                  </th>
                  <th scope="col" className="py-3 pr-6 font-normal">
                    Category
                  </th>
                  <th scope="col" className="py-3 pr-6 font-normal">
                    Price
                  </th>
                  <th scope="col" className="py-3 font-normal">
                    Status
                  </th>
                </tr>
              </thead>
              <tbody className="divide-y divide-border">
                {result.items.map((product) => (
                  <tr key={product.id}>
                    <td className="py-3 pr-4">
                      <Thumbnail src={product.image_url} alt="" size={48} />
                    </td>
                    <td className="py-3 pr-6">
                      <Link href={`/catalog/products/${product.id}`}>{product.name}</Link>
                      <span className="block text-sm text-fg-muted">
                        {product.variant_count}{" "}
                        {product.variant_count === 1 ? "variant" : "variants"}
                      </span>
                    </td>
                    <td className="py-3 pr-6">{product.category_name}</td>
                    <td className="py-3 pr-6 tabular-nums">
                      {displayPrice(product.base_price_minor, product.currency)}
                    </td>
                    <td className="py-3">
                      <Badge tone={product.status === "published" ? "accent" : "neutral"}>
                        {STATUS_LABELS[product.status] ?? product.status}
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
    </main>
  );
}
