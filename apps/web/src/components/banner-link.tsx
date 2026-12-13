import Link from "next/link";
import type { ReactNode } from "react";

import type { PublicBanner } from "@/lib/content";
import { localPath, storefrontHref } from "@/lib/routes";

// Kept apart from banner.tsx: the announcement bar renders this in the root layout, and
// banner.tsx brings next/image's client component into every page's bundle.
/** A banner's call to action: client navigation on this site, a plain safe link elsewhere. */
export function BannerLink({
  banner,
  className,
}: {
  readonly banner: PublicBanner;
  readonly className?: string;
}): ReactNode {
  if (banner.cta_url === null || banner.cta_label === null) return null;
  const local = localPath(banner.cta_url);
  if (local !== null) {
    return (
      <Link href={storefrontHref(local)} className={className}>
        {banner.cta_label}
      </Link>
    );
  }
  // The API only accepts https:// or same-site paths; anything else is not shown.
  if (!banner.cta_url.startsWith("https://")) return null;
  return (
    <a href={banner.cta_url} rel="noopener noreferrer" className={className}>
      {banner.cta_label}
    </a>
  );
}
