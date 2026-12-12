import type { Metadata, Route } from "next";
import Link from "next/link";
import type { ReactNode } from "react";

import { PageHeader } from "@/components/page-header";
import { adminProfile, can } from "@/lib/admin-api";

export const metadata: Metadata = { title: "Content" };

const AREAS: readonly { href: Route; title: string; text: string; permission: string }[] = [
  {
    href: "/content/pages",
    title: "Pages",
    text: "About, care, legal and other standing pages, with their SEO.",
    permission: "cms:manage",
  },
  {
    href: "/content/journal",
    title: "Journal",
    text: "Stories from the atelier, newest first on the storefront.",
    permission: "journal:manage",
  },
  {
    href: "/content/faqs",
    title: "FAQs",
    text: "Questions and answers grouped by topic.",
    permission: "cms:manage",
  },
  {
    href: "/content/redirects",
    title: "Redirects",
    text: "Send old addresses to new ones. Moving a page or product adds one automatically.",
    permission: "redirects:manage",
  },
];

export default async function ContentPage(): Promise<ReactNode> {
  const profile = await adminProfile();
  return (
    <main id="main" className="mx-auto flex w-full max-w-6xl flex-col gap-10 px-6 py-12">
      <PageHeader
        title="Content"
        description="Pages and posts marked noindex in their SEO settings are left out of the sitemap."
      />
      <ul className="grid gap-4 md:grid-cols-2">
        {AREAS.filter((area) => can(profile, area.permission)).map((area) => (
          <li key={area.href} className="flex flex-col gap-1 border border-border px-5 py-4">
            <Link href={area.href} className="text-xl">
              {area.title}
            </Link>
            <p className="text-fg-muted">{area.text}</p>
          </li>
        ))}
      </ul>
    </main>
  );
}
