import type { Metadata } from "next";
import type { ReactNode } from "react";

import { adminApi, must, requirePermission } from "@/lib/admin-api";

import { createPage } from "../actions.ts";
import { DocumentList, PAGES } from "../documents.tsx";

export const metadata: Metadata = { title: "Pages" };

export default async function PagesPage(): Promise<ReactNode> {
  await requirePermission("cms:manage");
  const docs = await must((await adminApi()).GET("/admin/content/pages"));
  return <DocumentList kind={PAGES} docs={docs} create={createPage} />;
}
