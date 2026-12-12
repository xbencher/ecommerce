import type { Metadata } from "next";
import { notFound } from "next/navigation";
import type { ReactNode } from "react";

import { adminApi, can, must, requirePermission } from "@/lib/admin-api";

import { deletePage, setPageSeo, updatePage } from "../../actions.ts";
import { DocumentEditor, PAGES } from "../../documents.tsx";

export const metadata: Metadata = { title: "Page" };

interface Props {
  readonly params: Promise<{ id: string }>;
}

export default async function PageEditor({ params }: Props): Promise<ReactNode> {
  const profile = await requirePermission("cms:manage");
  const { id } = await params;
  if (!/^[0-9a-f-]{36}$/.test(id)) notFound();
  const api = await adminApi();
  const doc = await must(
    api.GET("/admin/content/pages/{page_id}", { params: { path: { page_id: id } } }),
  );
  const seoAllowed = can(profile, "seo:manage");
  const seo = seoAllowed
    ? await must(
        api.GET("/admin/content/pages/{page_id}/seo", { params: { path: { page_id: id } } }),
      )
    : {
        meta_title: null,
        meta_description: null,
        canonical_url: null,
        noindex: false,
        og_image_url: null,
      };
  return (
    <DocumentEditor
      kind={PAGES}
      doc={doc}
      seo={seo}
      save={updatePage.bind(null, id)}
      remove={deletePage.bind(null, id)}
      saveSeo={seoAllowed ? setPageSeo.bind(null, id) : null}
    />
  );
}
