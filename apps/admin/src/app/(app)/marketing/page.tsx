import type { Metadata, Route } from "next";
import Link from "next/link";
import type { ReactNode } from "react";

import { PageHeader } from "@/components/page-header";
import { adminProfile, can } from "@/lib/admin-api";

export const metadata: Metadata = { title: "Marketing" };

const AREAS: readonly { href: Route; title: string; text: string; permission: string }[] = [
  {
    href: "/marketing/homepage",
    title: "Homepage",
    text: "Arrange the hero, featured collections and editorial blocks.",
    permission: "homepage:manage",
  },
  {
    href: "/marketing/banners",
    title: "Banners",
    text: "Hero and editorial banners, and the announcement bar, with schedules.",
    permission: "banners:manage",
  },
  {
    href: "/marketing/collections",
    title: "Collections",
    text: "Curated edits of pieces, each with its own page.",
    permission: "collections:manage",
  },
  {
    href: "/marketing/coupons",
    title: "Coupons",
    text: "Discount codes with limits, dates and eligibility rules.",
    permission: "coupons:manage",
  },
  {
    href: "/marketing/gift-cards",
    title: "Gift cards",
    text: "Issue store credit, follow each card's balance, and cancel a card.",
    permission: "gift_cards:manage",
  },
  {
    href: "/marketing/campaigns",
    title: "Campaigns",
    text: "Write and send newsletters, with a test copy first; see who no longer gets them.",
    permission: "newsletter:manage",
  },
  {
    href: "/marketing/newsletter",
    title: "Newsletter",
    text: "Confirmed subscribers and their consent, with CSV export.",
    permission: "newsletter:manage",
  },
];

export default async function MarketingPage(): Promise<ReactNode> {
  const profile = await adminProfile();
  const areas = AREAS.filter((area) => can(profile, area.permission));
  return (
    <main id="main" className="mx-auto flex w-full max-w-6xl flex-col gap-10 px-6 py-12">
      <PageHeader title="Marketing" />
      <ul className="grid gap-4 md:grid-cols-2">
        {areas.map((area) => (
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
