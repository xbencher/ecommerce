import type { Metadata } from "next";
import type { ReactNode } from "react";

import { adminApi, must, requirePermission } from "@/lib/admin-api";

import { createPost } from "../actions.ts";
import { DocumentList, POSTS } from "../documents.tsx";

export const metadata: Metadata = { title: "Journal" };

export default async function JournalPage(): Promise<ReactNode> {
  await requirePermission("journal:manage");
  const docs = await must((await adminApi()).GET("/admin/content/journal"));
  return <DocumentList kind={POSTS} docs={docs} create={createPost} />;
}
