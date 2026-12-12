import { csrfToken } from "@repo/auth";
import { Button, Input } from "@repo/ui";
import type { Metadata } from "next";
import Link from "next/link";
import { notFound } from "next/navigation";
import type { ReactNode } from "react";
import { z } from "zod";

import { ActionForm } from "@/components/action-form";
import { EmptyState, PageHeader, Section } from "@/components/page-header";
import { SortableList } from "@/components/sortable-list";
import {
  adminApi,
  adminProfile,
  can,
  must,
  requirePermission,
  type Schemas,
} from "@/lib/admin-api";
import { authConfig } from "@/lib/auth";
import { first } from "@/lib/operations";

import { deleteCollection, setCollectionProducts, updateCollection } from "../../actions.ts";
import { CollectionFields } from "../collection-fields.tsx";

export const metadata: Metadata = { title: "Collection" };

const MAX_PAGES = 10;
const searchSchema = z.string().trim().min(1).max(100).optional().catch(undefined);

interface Props {
  readonly params: Promise<{ id: string }>;
  readonly searchParams: Promise<Record<string, string | string[] | undefined>>;
}

type Product = Schemas["ProductSummary"];

/** Product names for the ids in the collection (and matches for "add"), when visible. */
async function products(
  ids: readonly string[],
  q: string | undefined,
): Promise<{
  readonly named: ReadonlyMap<string, Product>;
  readonly matches: readonly Product[];
}> {
  if (!can(await adminProfile(), "products:read")) return { named: new Map(), matches: [] };
  const api = await adminApi();
  const named = new Map<string, Product>();
  // The catalog is small (a luxury range); a few pages of 100 name every piece.
  for (let page = 1; page <= MAX_PAGES; page += 1) {
    const result = await api.GET("/admin/catalog/products", {
      params: { query: { page, page_size: 100 } },
    });
    for (const product of result.data?.items ?? []) named.set(product.id, product);
    if (result.data === undefined || page * 100 >= result.data.total) break;
  }
  if (q === undefined) return { named, matches: [] };
  const found = await api.GET("/admin/catalog/products", {
    params: { query: { q, page: 1, page_size: 20 } },
  });
  return {
    named,
    matches: (found.data?.items ?? []).filter((p) => !ids.includes(p.id)),
  };
}

export default async function CollectionPage({ params, searchParams }: Props): Promise<ReactNode> {
  await requirePermission("collections:manage");
  const { id } = await params;
  const q = searchSchema.parse(first((await searchParams)["q"]));
  const collections = await must((await adminApi()).GET("/admin/marketing/collections"));
  const collection = collections.find((c) => c.id === id);
  if (collection === undefined) notFound();
  const csrf = await csrfToken(authConfig);
  const { named, matches } = await products(collection.product_ids, q);
  const save = setCollectionProducts.bind(null, collection.id);
  return (
    <main id="main" className="mx-auto flex w-full max-w-6xl flex-col gap-10 px-6 py-12">
      <PageHeader
        back={<Link href="/marketing/collections">← Collections</Link>}
        title={collection.title}
        description={`/collections/${collection.slug}`}
      />
      <Section id="details" title="Details">
        <ActionForm
          action={updateCollection.bind(null, collection.id)}
          csrf={csrf}
          submitLabel="Save"
        >
          <input type="hidden" name="version" value={collection.updated_at} />
          <CollectionFields collection={collection} />
        </ActionForm>
      </Section>

      <Section
        id="pieces"
        title="Pieces"
        description="Drag, or use the move buttons, then save the order."
      >
        {collection.product_ids.length === 0 ? (
          <EmptyState title="No pieces yet. Search below to add some." />
        ) : (
          <SortableList
            label="Pieces"
            action={save}
            csrf={csrf}
            items={collection.product_ids.map((productId) => ({
              id: productId,
              label: named.get(productId)?.name ?? "A piece",
              content: (
                <span className="flex flex-wrap items-center justify-between gap-4">
                  <span>{named.get(productId)?.name ?? productId}</span>
                  <ActionForm action={save} csrf={csrf} submitLabel="Remove" variant="ghost">
                    {collection.product_ids
                      .filter((other) => other !== productId)
                      .map((other) => (
                        <input key={other} type="hidden" name="ids" value={other} />
                      ))}
                  </ActionForm>
                </span>
              ),
            }))}
          />
        )}
      </Section>

      {named.size === 0 && matches.length === 0 && q === undefined ? null : (
        <Section id="add" title="Add pieces">
          <search>
            <form method="get" className="flex flex-wrap items-end gap-4">
              <Input
                label="Search products"
                name="q"
                type="search"
                maxLength={100}
                defaultValue={q ?? ""}
              />
              <Button type="submit" variant="secondary">
                Search
              </Button>
            </form>
          </search>
          {q === undefined ? null : matches.length === 0 ? (
            <p className="text-fg-muted">Nothing else matches “{q}”.</p>
          ) : (
            <ul className="flex flex-col divide-y divide-border border-y border-border">
              {matches.map((product) => (
                <li
                  key={product.id}
                  className="flex flex-wrap items-center justify-between gap-4 py-3"
                >
                  <span>
                    {product.name}
                    <span className="block text-sm text-fg-muted">{product.category_name}</span>
                  </span>
                  <ActionForm action={save} csrf={csrf} submitLabel="Add" variant="secondary">
                    {[...collection.product_ids, product.id].map((other) => (
                      <input key={other} type="hidden" name="ids" value={other} />
                    ))}
                  </ActionForm>
                </li>
              ))}
            </ul>
          )}
        </Section>
      )}

      <Section id="delete" title="Delete" description="Its homepage sections go with it.">
        <ActionForm
          action={deleteCollection.bind(null, collection.id)}
          csrf={csrf}
          submitLabel="Delete collection"
          variant="secondary"
          confirm={`Delete ${collection.title}?`}
        />
      </Section>
    </main>
  );
}
