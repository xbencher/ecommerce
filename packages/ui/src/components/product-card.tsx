import Image from "next/image";
import Link from "next/link";
import type { ComponentProps, ReactNode } from "react";

import { formatMoney, type Money } from "../lib/money.ts";
import { Badge } from "./badge.tsx";

export interface ProductCardImage {
  readonly src: string;
  readonly alt: string;
  readonly width: number;
  readonly height: number;
}

export interface ProductCardProps {
  /** A typed route, or a URL object for paths that come from data (catalog slugs). */
  readonly href: ComponentProps<typeof Link>["href"];
  readonly name: string;
  /** Small caps line above the name, e.g. the category or collection. */
  readonly eyebrow?: string;
  readonly price: Money;
  /** Original price when on sale; must be higher than `price` to render. */
  readonly compareAtPrice?: Money;
  /** Null until the product has photography: a quiet placeholder keeps the grid aligned. */
  readonly image: ProductCardImage | null;
  /** The price is the lowest of several ("From ₹…"). */
  readonly priceFrom?: boolean;
  readonly customizable?: boolean;
  /** Only for the LCP card (first row above the fold); everything else lazy-loads. */
  readonly priority?: boolean;
  /** Responsive sizes hint for the grid the card sits in. */
  readonly sizes?: string;
}

const DEFAULT_SIZES = "(min-width: 1280px) 25vw, (min-width: 768px) 33vw, 50vw";

export function ProductCard({
  href,
  name,
  eyebrow,
  price,
  compareAtPrice,
  image,
  priceFrom = false,
  customizable = false,
  priority = false,
  sizes = DEFAULT_SIZES,
}: ProductCardProps): ReactNode {
  const onSale =
    compareAtPrice?.currency === price.currency && compareAtPrice.amountMinor > price.amountMinor;

  return (
    <article className="group relative flex flex-col gap-4">
      <div className="relative overflow-hidden bg-surface-raised">
        {image === null ? (
          <div aria-hidden="true" className="aspect-[4/5] w-full bg-surface-raised" />
        ) : (
          <Image
            src={image.src}
            alt={image.alt}
            width={image.width}
            height={image.height}
            sizes={sizes}
            preload={priority}
            fetchPriority={priority ? "high" : "auto"}
            className="aspect-[4/5] w-full object-cover transition-transform duration-slow ease-luxe group-hover:scale-[1.03]"
          />
        )}
        {onSale || customizable ? (
          <div className="absolute top-3 left-3 flex flex-col items-start gap-2">
            {onSale ? <Badge tone="sale">Sale</Badge> : null}
            {customizable ? (
              <Badge tone="neutral" className="bg-surface-raised">
                Personalise
              </Badge>
            ) : null}
          </div>
        ) : null}
      </div>
      <div className="flex flex-col gap-1">
        {eyebrow === undefined ? null : <p className="label-caps text-fg-muted">{eyebrow}</p>}
        <h3 className="text-xl">
          {/* The stretched link makes the whole card clickable with a single tab stop. */}
          <Link
            href={href}
            className="text-fg no-underline after:absolute after:inset-0 hover:underline"
          >
            {name}
          </Link>
        </h3>
        <p className="flex items-baseline gap-2 text-sm">
          {onSale ? (
            <>
              <span className="sr-only">Sale price</span>
              <span className="text-fg">
                {priceFrom ? "From " : ""}
                {formatMoney(price)}
              </span>
              <span className="sr-only">Original price</span>
              <s className="text-fg-muted">{formatMoney(compareAtPrice)}</s>
            </>
          ) : (
            <span className="text-fg">
              {priceFrom ? "From " : ""}
              {formatMoney(price)}
            </span>
          )}
        </p>
      </div>
    </article>
  );
}
