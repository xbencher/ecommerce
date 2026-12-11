import { isCurrencyCode, ProductCard } from "@repo/ui";
import type { ReactNode } from "react";

import type { ProductCard as Card } from "@/lib/catalog";
import { storefrontHref } from "@/lib/routes";

export interface ProductGridProps {
  readonly products: readonly Card[];
  /** Accessible name of the list. */
  readonly label: string;
  /** The first card may be the LCP element: only then is its image preloaded. */
  readonly priorityFirst?: boolean;
}

export function ProductGrid({
  products,
  label,
  priorityFirst = false,
}: ProductGridProps): ReactNode {
  return (
    <ul
      aria-label={label}
      className="grid grid-cols-2 gap-x-4 gap-y-10 md:grid-cols-3 xl:grid-cols-4"
    >
      {products.map((product, index) => {
        const currency = isCurrencyCode(product.currency) ? product.currency : "INR";
        return (
          <li key={product.id}>
            <ProductCard
              href={storefrontHref(product.path)}
              name={product.name}
              {...(product.subtitle === null ? {} : { eyebrow: product.subtitle })}
              price={{ amountMinor: product.price_minor, currency }}
              priceFrom={product.price_varies}
              {...(product.compare_at_price_minor === null
                ? {}
                : { compareAtPrice: { amountMinor: product.compare_at_price_minor, currency } })}
              image={
                product.image === null
                  ? null
                  : {
                      src: product.image.url,
                      alt: product.image.alt,
                      width: product.image.width,
                      height: product.image.height,
                    }
              }
              customizable={product.is_customizable}
              priority={priorityFirst && index === 0}
            />
          </li>
        );
      })}
    </ul>
  );
}
