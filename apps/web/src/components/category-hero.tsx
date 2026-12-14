import { formatMoney, isCurrencyCode } from "@repo/ui";
import Image from "next/image";
import Link from "next/link";
import type { ReactNode } from "react";

import type { ProductCard } from "@/lib/catalog";
import { storefrontHref } from "@/lib/routes";

export interface CategoryHeroProps {
  readonly name: string;
  readonly description: string;
  readonly total: number;
  readonly brand: string;
  /** Up to three of these become the photo panels; products without a photo are skipped. */
  readonly products: readonly ProductCard[];
  /** Sub-categories, shown as chips. */
  readonly children?: ReactNode;
}

/** User-perceived characters, so accented letters and emoji stay whole. */
function graphemes(text: string): string[] {
  return Array.from(new Intl.Segmenter().segment(text), (part) => part.segment);
}

/** Each panel sits a little lower and opens a little later than the one before it. */
const PANELS = [
  { offset: "", drift: "[--drift:4%]", delay: "[--panel-delay:0ms]" },
  { offset: "sm:mt-16", drift: "[--drift:12%]", delay: "[--panel-delay:160ms]" },
  { offset: "sm:mt-6", drift: "[--drift:8%]", delay: "[--panel-delay:320ms]" },
] as const;

/**
 * The opening of a collection page: the title rises letter by letter, three product photos
 * wipe open in sequence and drift on scroll, and a ribbon runs across the page. Everything is
 * CSS: it plays on load without JavaScript and is static for reduced motion.
 */
export function CategoryHero({
  name,
  description,
  total,
  brand,
  products,
  children,
}: CategoryHeroProps): ReactNode {
  const featured = products.filter((product) => product.image !== null).slice(0, PANELS.length);
  const ribbon = [
    name,
    "New season",
    `Designed by ${brand}`,
    "Made in small runs",
    "Personalise yours",
  ];
  return (
    <section aria-labelledby="collection-title" className="flex flex-col gap-10 sm:gap-14">
      <div className="flex items-end justify-between gap-6 text-sm text-fg-muted">
        <p className="ui-fade-in [--fade-delay:100ms]">The collection · {brand}</p>
        <p className="ui-fade-in tabular-nums [--fade-delay:250ms]">
          ({String(total).padStart(2, "0")}) {total === 1 ? "piece" : "pieces"}
        </p>
      </div>

      <h1
        id="collection-title"
        className="-mt-4 text-[clamp(2.5rem,8vw,6.5rem)] leading-[0.9] font-semibold tracking-[-0.05em] uppercase"
      >
        <span className="sr-only">{name}</span>
        <span aria-hidden="true" className="ui-chars">
          {graphemes(name).map((char, index) => (
            // Letters repeat, so the position is part of the key.
            <span key={`${String(index)}-${char}`} className="ui-char">
              {char}
            </span>
          ))}
          <span className="ui-char text-primary">.</span>
        </span>
      </h1>

      <div className="grid items-end gap-10 lg:grid-cols-[minmax(0,1fr)_minmax(0,2fr)]">
        <div className="flex flex-col gap-8 lg:pb-10">
          {description.trim() === "" ? null : (
            <p className="ui-fade-in max-w-md text-lg text-fg-muted [--fade-delay:700ms]">
              {description}
            </p>
          )}
          {children}
          <a
            href="#results"
            className="ui-fade-in group inline-flex w-fit items-center gap-4 text-sm text-fg no-underline [--fade-delay:900ms]"
          >
            <span aria-hidden="true" className="relative h-12 w-px overflow-clip bg-border-subtle">
              <span className="ui-scroll-cue absolute inset-0 bg-primary" />
            </span>
            <span className="transition-colors duration-fast ease-standard group-hover:text-link">
              Scroll to shop
            </span>
          </a>
        </div>

        {featured.length === 0 ? null : (
          <ul aria-label={`Featured ${name}`} className="grid grid-cols-3 gap-3 sm:gap-5">
            {featured.map((product, index) => {
              const panel = PANELS[index] ?? PANELS[0];
              const image = product.image;
              if (image === null) return null;
              const currency = isCurrencyCode(product.currency) ? product.currency : "INR";
              return (
                <li key={product.id} className={`ui-drift ${panel.offset} ${panel.drift}`}>
                  <div className={`ui-panel group relative ${panel.delay}`}>
                    <Link href={storefrontHref(product.path)} className="block no-underline">
                      <Image
                        src={image.url}
                        alt={image.alt}
                        width={image.width}
                        height={image.height}
                        sizes="(min-width: 1024px) 22vw, 33vw"
                        preload={index === 0}
                        fetchPriority={index === 0 ? "high" : "auto"}
                        className="aspect-[3/4] w-full object-cover transition-[scale] duration-slow ease-standard motion-safe:group-hover:scale-105"
                      />
                      <span className="ui-fade-in absolute inset-x-2 bottom-2 hidden flex-col rounded-2xl bg-surface/85 px-3 py-2 text-xs backdrop-blur-md [--fade-delay:1500ms] sm:flex">
                        <span className="truncate font-medium text-fg">{product.name}</span>
                        <span className="text-fg-muted tabular-nums">
                          {product.price_varies ? "From " : ""}
                          {formatMoney({ amountMinor: product.price_minor, currency })}
                        </span>
                      </span>
                    </Link>
                  </div>
                </li>
              );
            })}
          </ul>
        )}
      </div>

      {/* Decorative: the words repeat the title and the brand line. */}
      <div
        aria-hidden="true"
        className="ui-marquee mx-[calc(50%-50vw-2rem)] -rotate-1 bg-primary py-3 text-on-primary"
      >
        <div className="ui-marquee-track">
          {[0, 1].map((copy) => (
            <ul key={copy} className="flex shrink-0 items-center">
              {ribbon.map((word) => (
                <li
                  key={word}
                  className="flex items-center gap-8 pr-8 text-lg font-semibold tracking-tight uppercase sm:text-2xl"
                >
                  {word}
                  <span className="text-base">✦</span>
                </li>
              ))}
            </ul>
          ))}
        </div>
      </div>
    </section>
  );
}
