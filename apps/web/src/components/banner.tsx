import Image from "next/image";
import type { ReactNode } from "react";

import type { PublicBanner } from "@/lib/content";
import { BannerLink } from "./banner-link.tsx";

/** Light banners sit on the grey panel; dark ones become an ink band (ADR 0022). */
const THEMES = {
  ivory: "street",
  noir: "ink",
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
    <div
      data-theme={THEMES[banner.theme]}
      className="grid overflow-hidden bg-surface-raised text-fg md:grid-cols-2"
    >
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
        <Heading className="text-5xl sm:text-7xl">{banner.title}</Heading>
        {banner.subtitle === null ? null : (
          <p className="text-lg text-fg-muted">{banner.subtitle}</p>
        )}
        <BannerLink
          banner={banner}
          className="label-caps inline-flex min-h-12 items-center self-start rounded-full bg-primary px-7 text-on-primary no-underline hover:bg-primary-hover hover:text-on-primary-hover"
        />
      </div>
    </div>
  );
}
