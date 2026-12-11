import { csrfToken } from "@repo/auth";
import { Badge } from "@repo/ui";
import type { Metadata } from "next";
import Link from "next/link";
import type { ReactNode } from "react";

import { ActionForm } from "@/components/action-form";
import { EmptyState, PageHeader, Section } from "@/components/page-header";
import { SortableList } from "@/components/sortable-list";
import { adminApi, can, must, requirePermission } from "@/lib/admin-api";
import { authConfig } from "@/lib/auth";
import { childrenOf, flattenTree } from "@/lib/category-tree";

import { createCategory, reorderCategories } from "./actions.ts";
import { CategoryFields } from "./category-fields.tsx";

export const metadata: Metadata = { title: "Categories" };

export default async function CategoriesPage(): Promise<ReactNode> {
  const profile = await requirePermission("categories:read");
  const manage = can(profile, "categories:manage");
  const api = await adminApi();
  const [categories, csrf] = await Promise.all([
    must(api.GET("/admin/catalog/categories")),
    csrfToken(authConfig),
  ]);
  const tree = flattenTree(categories);
  const parents = tree.map(({ item, trail }) => ({ value: item.id, label: trail }));
  const topLevel = childrenOf(categories, null);

  return (
    <main id="main" className="mx-auto flex w-full max-w-6xl flex-col gap-12 px-6 py-12">
      <PageHeader
        title="Categories"
        description="How the storefront is organised. Each category decides which attributes its products use."
      />

      <Section id="tree" title="All categories">
        {tree.length === 0 ? (
          <EmptyState title="No categories yet">
            <p className="text-fg-muted">
              {manage ? "Create the first one below." : "Ask a catalog manager to add one."}
            </p>
          </EmptyState>
        ) : (
          <ul className="flex flex-col divide-y divide-border border-y border-border">
            {tree.map(({ item, depth }) => (
              <li
                key={item.id}
                className="flex flex-wrap items-center justify-between gap-3 py-3"
                style={{ paddingInlineStart: `${String(depth * 1.5)}rem` }}
              >
                <Link href={`/catalog/categories/${item.id}`} className="min-h-11 content-center">
                  {item.name}
                </Link>
                <span className="flex items-center gap-3 text-sm text-fg-muted">
                  <span>/{item.slug}</span>
                  <span>
                    {item.product_count} {item.product_count === 1 ? "product" : "products"}
                  </span>
                  {item.is_active ? null : <Badge>Hidden</Badge>}
                </span>
              </li>
            ))}
          </ul>
        )}
      </Section>

      {manage && topLevel.length > 1 ? (
        <Section
          id="order"
          title="Top-level order"
          description="The order of the storefront's main navigation. Drag, or use the arrow buttons."
        >
          <SortableList
            label="Top-level categories"
            csrf={csrf}
            action={reorderCategories.bind(null, null)}
            items={topLevel.map((c) => ({ id: c.id, label: c.name, content: c.name }))}
          />
        </Section>
      ) : null}

      {manage ? (
        <Section id="new" title="New category">
          <ActionForm
            action={createCategory}
            csrf={csrf}
            submitLabel="Create category"
            resetOnSuccess
          >
            <CategoryFields parents={parents} />
          </ActionForm>
        </Section>
      ) : null}
    </main>
  );
}
