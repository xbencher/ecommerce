import Image from "next/image";
import type { ReactNode } from "react";

import type { PublicBanner } from "@/lib/content";
import { BannerLink } from "./banner-link.tsx";

const THEMES = {
  ivory: "bg-surface-raised text-fg",
  noir: "bg-primary text-on-primary",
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
    <div className={`grid overflow-hidden rounded-3xl md:grid-cols-2 ${THEMES[banner.theme]}`}>
      {banner.image === null ? null : (
        <div data-reveal="media" className="relative aspect-[4/3] md:aspect-auto md:min-h-96">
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
        <Heading className="text-4xl font-semibold tracking-tight sm:text-6xl">
          {banner.title}
        </Heading>
        {banner.subtitle === null ? null : <p className="text-lg opacity-80">{banner.subtitle}</p>}
        <BannerLink
          banner={banner}
          className="inline-flex min-h-12 items-center self-start rounded-full border border-current px-7 text-sm font-medium text-current no-underline transition-transform duration-fast ease-standard motion-safe:hover:scale-105"
        />
      </div>
    </div>
  );
}
