import type { Metadata } from "next";
import { notFound } from "next/navigation";
import type { ReactNode } from "react";

import { adminApi, can, must, requirePermission } from "@/lib/admin-api";

import { deletePost, setPostSeo, updatePost } from "../../actions.ts";
import { DocumentEditor, POSTS } from "../../documents.tsx";

export const metadata: Metadata = { title: "Journal post" };

interface Props {
  readonly params: Promise<{ id: string }>;
}

export default async function PostEditor({ params }: Props): Promise<ReactNode> {
  const profile = await requirePermission("journal:manage");
  const { id } = await params;
  if (!/^[0-9a-f-]{36}$/.test(id)) notFound();
  const api = await adminApi();
  const doc = await must(
    api.GET("/admin/content/journal/{post_id}", { params: { path: { post_id: id } } }),
  );
  const seoAllowed = can(profile, "seo:manage");
  const seo = seoAllowed
    ? await must(
        api.GET("/admin/content/journal/{post_id}/seo", { params: { path: { post_id: id } } }),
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
      kind={POSTS}
      doc={doc}
      seo={seo}
      save={updatePost.bind(null, id)}
      remove={deletePost.bind(null, id)}
      saveSeo={seoAllowed ? setPostSeo.bind(null, id) : null}
    />
  );
}
