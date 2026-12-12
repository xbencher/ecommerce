import { csrfToken } from "@repo/auth";
import { Badge } from "@repo/ui";
import type { Metadata } from "next";
import { connection } from "next/server";
import Link from "next/link";
import type { ReactNode } from "react";

import { ActionForm } from "@/components/action-form";
import { EmptyState, PageHeader, Section } from "@/components/page-header";
import { adminApi, must, requirePermission } from "@/lib/admin-api";
import { authConfig } from "@/lib/auth";

import { createBanner } from "../actions.ts";
import { BannerFields } from "./banner-fields.tsx";
import { bannerState, PLACEMENTS } from "./placements.ts";

export const metadata: Metadata = { title: "Banners" };

export default async function BannersPage(): Promise<ReactNode> {
  await requirePermission("banners:manage");
  await connection();
  const banners = await must((await adminApi()).GET("/admin/marketing/banners"));
  const now = new Date();
  return (
    <main id="main" className="mx-auto flex w-full max-w-6xl flex-col gap-10 px-6 py-12">
      <PageHeader
        back={<Link href="/marketing">← Marketing</Link>}
        title="Banners"
        description="Scheduled banners start and end on time on the storefront by themselves."
      />
      <Section id="banners" title="All banners">
        {banners.length === 0 ? (
          <EmptyState title="No banners yet" />
        ) : (
          <ul className="flex flex-col divide-y divide-border border-y border-border">
            {banners.map((banner) => (
              <li
                key={banner.id}
                className="flex flex-wrap items-center justify-between gap-4 py-3"
              >
                <span className="flex flex-col">
                  <Link href={`/marketing/banners/${banner.id}`}>{banner.title}</Link>
                  <span className="text-sm text-fg-muted">
                    {PLACEMENTS[banner.placement]}
                    {banner.image_url === null && banner.placement !== "announcement_bar"
                      ? " · no image"
                      : ""}
                  </span>
                </span>
                <Badge tone={bannerState(banner, now) === "Live" ? "accent" : "neutral"}>
                  {bannerState(banner, now)}
                </Badge>
              </li>
            ))}
          </ul>
        )}
      </Section>
      <Section id="new" title="New banner">
        <ActionForm
          action={createBanner}
          csrf={await csrfToken(authConfig)}
          submitLabel="Create banner"
        >
          <BannerFields />
        </ActionForm>
      </Section>
    </main>
  );
}
