import { csrfToken } from "@repo/auth";
import { Badge } from "@repo/ui";
import type { Metadata } from "next";
import Link from "next/link";
import type { ReactNode } from "react";

import { ActionForm } from "@/components/action-form";
import { EmptyState, PageHeader, Section } from "@/components/page-header";
import { adminApi, must, requirePermission } from "@/lib/admin-api";
import { authConfig } from "@/lib/auth";

import { createCollection } from "../actions.ts";
import { CollectionFields } from "./collection-fields.tsx";

export const metadata: Metadata = { title: "Collections" };

export default async function CollectionsPage(): Promise<ReactNode> {
  await requirePermission("collections:manage");
  const collections = await must((await adminApi()).GET("/admin/marketing/collections"));
  return (
    <main id="main" className="mx-auto flex w-full max-w-6xl flex-col gap-10 px-6 py-12">
      <PageHeader
        back={<Link href="/marketing">← Marketing</Link>}
        title="Collections"
        description="Curated edits. Hidden pieces (drafts, archived) never show, even when listed here."
      />
      <Section id="collections" title="All collections">
        {collections.length === 0 ? (
          <EmptyState title="No collections yet" />
        ) : (
          <ul className="flex flex-col divide-y divide-border border-y border-border">
            {collections.map((collection) => (
              <li
                key={collection.id}
                className="flex flex-wrap items-center justify-between gap-4 py-3"
              >
                <span className="flex flex-col">
                  <Link href={`/marketing/collections/${collection.id}`}>{collection.title}</Link>
                  <span className="text-sm text-fg-muted">
                    /collections/{collection.slug} · {collection.product_ids.length} piece(s)
                  </span>
                </span>
                <Badge tone={collection.status === "published" ? "accent" : "neutral"}>
                  {collection.status === "published" ? "Published" : "Draft"}
                </Badge>
              </li>
            ))}
          </ul>
        )}
      </Section>
      <Section id="new" title="New collection">
        <ActionForm
          action={createCollection}
          csrf={await csrfToken(authConfig)}
          submitLabel="Create collection"
        >
          <CollectionFields />
        </ActionForm>
      </Section>
    </main>
  );
}
