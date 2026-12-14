import { connection } from "next/server";
import { Suspense, type ReactNode } from "react";

import { BannerLink } from "@/components/banner-link";
import { getLiveStorefront } from "@/lib/content";

/** The first live announcement, read from the cached storefront content at request time. */
async function Announcement(): Promise<ReactNode> {
  await connection();
  const banner = (await getLiveStorefront()).announcements[0];
  if (banner === undefined) return null;
  return (
    <aside aria-label="Announcement" data-theme="ink" className="bg-surface text-fg">
      <p className="mx-auto flex max-w-7xl flex-wrap items-center justify-center gap-x-4 px-6 py-2 text-center text-sm tracking-wide uppercase">
        <span>{banner.title}</span>
        {banner.subtitle === null ? null : <span className="text-fg-muted">{banner.subtitle}</span>}
        <BannerLink banner={banner} className="text-current underline underline-offset-4" />
      </p>
    </aside>
  );
}

export function AnnouncementBar(): ReactNode {
  return (
    <Suspense fallback={null}>
      <Announcement />
    </Suspense>
  );
}
