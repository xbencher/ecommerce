import { csrfToken } from "@repo/auth";
import { Checkbox, Input, Select } from "@repo/ui";
import type { Metadata } from "next";
import Link from "next/link";
import type { ReactNode } from "react";

import { ActionForm } from "@/components/action-form";
import { EmptyState, PageHeader, Section } from "@/components/page-header";
import { adminApi, must, requirePermission } from "@/lib/admin-api";
import { authConfig } from "@/lib/auth";
import { flattenTree } from "@/lib/category-tree";

import { createProduct } from "../actions.ts";

export const metadata: Metadata = { title: "New product" };

export default async function NewProductPage(): Promise<ReactNode> {
  await requirePermission("products:create");
  const api = await adminApi();
  const [categories, csrf] = await Promise.all([
    must(api.GET("/admin/catalog/categories")),
    csrfToken(authConfig),
  ]);
  const options = flattenTree(categories).map(({ item, trail }) => ({
    value: item.id,
    label: trail,
  }));

  return (
    <main id="main" className="mx-auto flex w-full max-w-3xl flex-col gap-10 px-6 py-12">
      <PageHeader
        title="New product"
        description="Start with the essentials. The product is saved as a draft; add images, variants and details next."
        back={<Link href="/catalog/products">← All products</Link>}
      />
      <Section id="essentials" title="Essentials">
        {options.length === 0 ? (
          <EmptyState title="No categories yet">
            <p className="text-fg-muted">
              Every product belongs to a category.{" "}
              <Link href="/catalog/categories">Create one first.</Link>
            </p>
          </EmptyState>
        ) : (
          <ActionForm action={createProduct} csrf={csrf} submitLabel="Create draft">
            <Select
              label="Category"
              name="category_id"
              required
              placeholder="Choose a category"
              options={options}
            />
            <Input label="Name" name="name" required maxLength={200} />
            <Input
              label="URL slug"
              name="slug"
              required
              maxLength={160}
              pattern="[a-z0-9]+(-[a-z0-9]+)*"
              hint="Lowercase letters, numbers and hyphens, e.g. carre-silk-scarf."
            />
            <Input
              label="Price (₹)"
              name="base_price"
              required
              inputMode="decimal"
              pattern="[0-9,]+(\.[0-9]{1,2})?"
              hint="Including GST, e.g. 45000 or 45,000.50."
            />
            <Checkbox label="Sold ready-made" name="is_ready_stock" defaultChecked />
            <Checkbox label="Can be customised" name="is_customizable" />
          </ActionForm>
        )}
      </Section>
    </main>
  );
}
