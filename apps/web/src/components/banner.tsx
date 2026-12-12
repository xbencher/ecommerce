import Image from "next/image";
import Link from "next/link";
import type { ReactNode } from "react";

import type { PublicBanner } from "@/lib/content";
import { localPath, storefrontHref } from "@/lib/routes";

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

const THEMES = {
  ivory: "bg-surface-raised text-fg",
  noir: "bg-onyx text-ivory",
} satisfies Record<PublicBanner["theme"], string>;

/** A hero or editorial banner: image beside (or behind, on small screens) the words. */
export function FeatureBanner({
  banner,
  headingLevel,
  priority,
}: {
  readonly banner: PublicBanner;
  readonly headingLevel: 2 | 3;
  readonly priority: boolean;
}): ReactNode {
  const Heading = headingLevel === 2 ? "h2" : "h3";
  return (
    <div className={`grid overflow-hidden md:grid-cols-2 ${THEMES[banner.theme]}`}>
      {banner.image === null ? null : (
        <div className="relative aspect-[4/3] md:aspect-auto md:min-h-96">
          <Image
            src={banner.image.url}
            alt={banner.image.alt}
            fill
            preload={priority}
            sizes="(min-width: 768px) 50vw, 100vw"
            className="object-cover"
          />
        </div>
      )}
      <div className="flex flex-col justify-center gap-5 p-8 sm:p-12">
        <Heading className="text-4xl sm:text-5xl">{banner.title}</Heading>
        {banner.subtitle === null ? null : <p className="text-lg opacity-80">{banner.subtitle}</p>}
        <BannerLink
          banner={banner}
          className="label-caps inline-flex min-h-11 items-center self-start border border-current px-6 text-current no-underline"
        />
      </div>
    </div>
  );
}
