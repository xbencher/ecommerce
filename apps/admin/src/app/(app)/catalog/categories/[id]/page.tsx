import { csrfToken } from "@repo/auth";
import { Checkbox } from "@repo/ui";
import type { Metadata } from "next";
import Link from "next/link";
import type { ReactNode } from "react";

import { ActionForm } from "@/components/action-form";
import { EmptyState, PageHeader, Section } from "@/components/page-header";
import { SeoFields } from "@/components/seo-fields";
import { SortableList } from "@/components/sortable-list";
import { adminApi, can, must, requirePermission } from "@/lib/admin-api";
import { authConfig } from "@/lib/auth";
import { childrenOf, flattenTree, subtreeIds } from "@/lib/category-tree";

import {
  deleteCategory,
  reorderCategories,
  reorderCategoryAttributes,
  setCategoryAttributes,
  setCategorySeo,
  updateCategory,
} from "../actions.ts";
import { CategoryFields } from "../category-fields.tsx";

interface Props {
  readonly params: Promise<{ id: string }>;
}

export async function generateMetadata({ params }: Props): Promise<Metadata> {
  const { id } = await params;
  const api = await adminApi();
  const category = await must(
    api.GET("/admin/catalog/categories/{category_id}", { params: { path: { category_id: id } } }),
  );
  return { title: `${category.name} · Categories` };
}

export default async function CategoryPage({ params }: Props): Promise<ReactNode> {
  const { id } = await params;
  const profile = await requirePermission("categories:read");
  const manage = can(profile, "categories:manage");
  const editSeo = can(profile, "seo:manage");
  const api = await adminApi();
  const path = { params: { path: { category_id: id } } };
  const [category, all, links, attributes, seo, csrf] = await Promise.all([
    must(api.GET("/admin/catalog/categories/{category_id}", path)),
    must(api.GET("/admin/catalog/categories")),
    must(api.GET("/admin/catalog/categories/{category_id}/attributes", path)),
    can(profile, "attributes:read") ? must(api.GET("/admin/catalog/attributes")) : [],
    must(api.GET("/admin/catalog/categories/{category_id}/seo", path)),
    csrfToken(authConfig),
  ]);
  const excluded = subtreeIds(all, category.id);
  const parents = flattenTree(all)
    .filter(({ item }) => !excluded.has(item.id))
    .map(({ item, trail }) => ({ value: item.id, label: trail }));
  const children = childrenOf(all, category.id);
  const linked = new Map(links.map((link) => [link.attribute_id, link]));
  const ordered = [
    ...links.flatMap((link) => attributes.filter((a) => a.id === link.attribute_id)),
    ...attributes.filter((a) => !linked.has(a.id)),
  ];

  return (
    <main id="main" className="mx-auto flex w-full max-w-5xl flex-col gap-12 px-6 py-12">
      <PageHeader
        title={category.name}
        description={`/${category.slug} · ${String(category.product_count)} products`}
        back={<Link href="/catalog/categories">← All categories</Link>}
      />

      <Section id="details" title="Details">
        {manage ? (
          <ActionForm
            action={updateCategory.bind(null, category.id)}
            csrf={csrf}
            submitLabel="Save details"
          >
            <input type="hidden" name="expected_updated_at" value={category.updated_at} />
            <CategoryFields parents={parents} category={category} />
          </ActionForm>
        ) : (
          <p className="text-fg-muted">{category.description || "No description."}</p>
        )}
      </Section>

      <Section
        id="attributes"
        title="Attributes"
        description="What products in this category record. Variant options (colour, size…) define the sellable variants; required attributes must be set before publishing."
      >
        {ordered.length === 0 ? (
          <EmptyState title="No attributes defined yet">
            <Link href="/catalog/attributes">Create attributes</Link>
          </EmptyState>
        ) : manage ? (
          <ActionForm
            action={setCategoryAttributes.bind(null, category.id)}
            csrf={csrf}
            submitLabel="Save attributes"
          >
            <fieldset className="flex flex-col divide-y divide-border border-y border-border">
              <legend className="sr-only">Attributes used by this category</legend>
              {ordered.map((attribute) => (
                <div key={attribute.id} className="flex flex-wrap items-center gap-x-8 py-2">
                  <Checkbox
                    label={`${attribute.name}${attribute.is_variant_axis ? " (variant option)" : ""}`}
                    name="attribute"
                    value={attribute.id}
                    defaultChecked={linked.has(attribute.id)}
                    className="min-w-64"
                  />
                  {attribute.is_variant_axis ? null : (
                    <Checkbox
                      label="Required"
                      name="required"
                      value={attribute.id}
                      defaultChecked={linked.get(attribute.id)?.is_required ?? false}
                    />
                  )}
                </div>
              ))}
            </fieldset>
          </ActionForm>
        ) : (
          <ul className="list-disc pl-6">
            {links.map((link) => (
              <li key={link.attribute_id}>
                {link.name}
                {link.is_required ? " (required)" : ""}
              </li>
            ))}
          </ul>
        )}
        {manage && links.length > 1 ? (
          <SortableList
            label="Attribute display order"
            csrf={csrf}
            action={reorderCategoryAttributes.bind(null, category.id)}
            items={links.map((link) => ({
              id: link.attribute_id,
              label: link.name,
              content: link.name,
            }))}
          />
        ) : null}
      </Section>

      {children.length > 0 ? (
        <Section id="children" title="Subcategories">
          {manage && children.length > 1 ? (
            <SortableList
              label="Subcategories"
              csrf={csrf}
              action={reorderCategories.bind(null, category.id)}
              items={children.map((c) => ({
                id: c.id,
                label: c.name,
                content: <Link href={`/catalog/categories/${c.id}`}>{c.name}</Link>,
              }))}
            />
          ) : (
            <ul className="list-disc pl-6">
              {children.map((c) => (
                <li key={c.id}>
                  <Link href={`/catalog/categories/${c.id}`}>{c.name}</Link>
                </li>
              ))}
            </ul>
          )}
        </Section>
      ) : null}

      <Section
        id="seo"
        title="Search and sharing"
        description="Leave blank to use the category's own name and description."
      >
        <SeoFields
          seo={seo}
          csrf={csrf}
          action={editSeo ? setCategorySeo.bind(null, category.id) : null}
          images={[]}
        />
      </Section>

      {manage ? (
        <Section
          id="delete"
          title="Delete category"
          description="Only an empty category (no subcategories or products) can be deleted."
        >
          <ActionForm
            action={deleteCategory.bind(null, category.id)}
            csrf={csrf}
            submitLabel="Delete category"
            variant="secondary"
            confirm={`Delete ${category.name}? This cannot be undone.`}
          />
        </Section>
      ) : null}
    </main>
  );
}
