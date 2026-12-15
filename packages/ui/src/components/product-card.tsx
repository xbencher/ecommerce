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

export interface ProductCardOption {
  readonly name: string;
  /** "color" axes render as swatch dots; anything else as a short list of labels. */
  readonly kind: string;
  readonly values: readonly { readonly label: string; readonly hexColor: string | null }[];
}

export interface ProductCardProps {
  /** A typed route, or a URL object for paths that come from data (catalog slugs). */
  readonly href: ComponentProps<typeof Link>["href"];
  readonly name: string;
  /** Small line above the name, e.g. the material or collection. */
  readonly eyebrow?: string;
  readonly price: Money;
  /** Original price when on sale; must be higher than `price` to render. */
  readonly compareAtPrice?: Money;
  /** Null until the product has photography: a quiet placeholder keeps the grid aligned. */
  readonly image: ProductCardImage | null;
  /** A second photo that fades in on hover (decorative: the cover carries the alt text). */
  readonly hoverImage?: ProductCardImage | null;
  /** Variant axes: colours as dots, sizes as a list. */
  readonly options?: readonly ProductCardOption[];
  /** The price is the lowest of several ("From ₹…"). */
  readonly priceFrom?: boolean;
  readonly customizable?: boolean;
  /** Only for the LCP card (first row above the fold); everything else lazy-loads. */
  readonly priority?: boolean;
  /** Responsive sizes hint for the grid the card sits in. */
  readonly sizes?: string;
}

const DEFAULT_SIZES = "(min-width: 1280px) 25vw, (min-width: 768px) 33vw, 50vw";
const MAX_SWATCHES = 5;

function OptionSummary({ options }: { readonly options: readonly ProductCardOption[] }): ReactNode {
  const colours = options.find((option) => option.kind === "color");
  const others = options.filter((option) => option !== colours);
  if (colours === undefined && others.length === 0) return null;
  const shown = colours?.values.slice(0, MAX_SWATCHES) ?? [];
  const more = (colours?.values.length ?? 0) - shown.length;
  return (
    <div className="mt-1 flex min-w-0 items-center gap-3">
      {colours === undefined ? null : (
        <p className="flex shrink-0 items-center gap-1.5">
          <span className="sr-only">
            {colours.name}: {colours.values.map((value) => value.label).join(", ")}
          </span>
          {shown.map((value) => (
            <span
              key={value.label}
              aria-hidden="true"
              title={value.label}
              className="size-3 rounded-full border border-fg-muted/70"
              style={value.hexColor === null ? undefined : { backgroundColor: value.hexColor }}
            />
          ))}
          {more > 0 ? (
            <span aria-hidden="true" className="text-xs text-fg-muted">
              +{more}
            </span>
          ) : null}
        </p>
      )}
      {others.map((option) => (
        <p key={option.name} className="min-w-0 truncate text-xs text-fg-muted">
          <span className="sr-only">{option.name}: </span>
          {option.values.map((value) => value.label).join(" · ")}
        </p>
      ))}
    </div>
  );
}

export function ProductCard({
  href,
  name,
  eyebrow,
  price,
  compareAtPrice,
  image,
  hoverImage = null,
  options = [],
  priceFrom = false,
  customizable = false,
  priority = false,
  sizes = DEFAULT_SIZES,
}: ProductCardProps): ReactNode {
  const onSale =
    compareAtPrice?.currency === price.currency && compareAtPrice.amountMinor > price.amountMinor;

  return (
    <article className="group relative flex flex-col gap-4">
      <div className="relative overflow-hidden rounded-2xl bg-surface-raised">
        {image === null ? (
          <div aria-hidden="true" className="aspect-[3/4] w-full bg-surface-raised" />
        ) : (
          <Image
            src={image.src}
            alt={image.alt}
            width={image.width}
            height={image.height}
            sizes={sizes}
            preload={priority}
            fetchPriority={priority ? "high" : "auto"}
            className="aspect-[3/4] w-full object-cover transition-transform duration-slow ease-standard motion-safe:group-hover:scale-105"
          />
        )}
        {image === null || hoverImage === null ? null : (
          <Image
            src={hoverImage.src}
            alt=""
            aria-hidden="true"
            width={hoverImage.width}
            height={hoverImage.height}
            sizes={sizes}
            loading="lazy"
            className="absolute inset-0 h-full w-full object-cover opacity-0 transition-[opacity,scale] duration-500 ease-standard group-hover:opacity-100 motion-safe:group-hover:scale-105"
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
        {/* Hover cue only: the whole card is already one link, so this is not a second stop. */}
        <span
          aria-hidden="true"
          className="pointer-events-none absolute inset-x-3 bottom-3 flex min-h-11 items-center justify-center rounded-full bg-surface/95 text-sm font-medium text-fg shadow-sm backdrop-blur-sm transition-[opacity,transform,background-color,color] duration-base ease-decelerate md:translate-y-2 md:opacity-0 md:group-focus-within:translate-y-0 md:group-focus-within:opacity-100 md:group-hover:translate-y-0 md:group-hover:opacity-100 group-hover:bg-primary group-hover:text-on-primary"
        >
          View product
        </span>
      </div>
      {/* Two cards fit across a phone, so there the price goes under the name. */}
      <div className="grid items-start gap-2 sm:grid-cols-[minmax(0,1fr)_auto] sm:gap-3">
        <div className="flex min-w-0 flex-col gap-1">
          {eyebrow === undefined ? null : (
            <p className="truncate text-xs text-fg-muted">{eyebrow}</p>
          )}
          <h3 className="line-clamp-2 text-lg leading-tight">
            {/* The stretched link makes the whole card clickable with a single tab stop. */}
            <Link
              href={href}
              className="text-fg no-underline transition-colors duration-fast ease-standard after:absolute after:inset-0 hover:text-link"
            >
              {name}
            </Link>
          </h3>
          <OptionSummary options={options} />
        </div>
        <p className="flex shrink-0 items-baseline gap-2 text-sm tabular-nums sm:flex-col sm:items-end sm:gap-0">
          {onSale ? (
            <>
              <span className="sr-only">Sale price</span>
              <span className="text-fg">
                {priceFrom ? "From " : ""}
                {formatMoney(price)}
              </span>
              <span className="sr-only">Original price</span>
              <s className="text-xs text-fg-muted">{formatMoney(compareAtPrice)}</s>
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
