import type { Metadata } from "next";

import type { NavCategory, ProductPage, RichNode, Schemas } from "./catalog.ts";

/** Values JSON-LD may hold. */
export type JsonLdValue = string | number | boolean | null | JsonLdObject | readonly JsonLdValue[];
export interface JsonLdObject {
  readonly [key: string]: JsonLdValue;
}

type Seo = Schemas["SeoOut"];

const DESCRIPTION_LENGTH = 160;

/** Plain text of rich text, for meta descriptions and JSON-LD. */
export function plainText(nodes: readonly RichNode[]): string {
  const parts: string[] = [];
  const visit = (node: RichNode): void => {
    if (node.text !== null && node.text !== undefined) parts.push(node.text);
    if (node.type === "line_break") parts.push(" ");
    for (const child of node.children) visit(child);
    if (node.type !== "text" && node.type !== "strong" && node.type !== "emphasis") {
      parts.push(" ");
    }
  };
  for (const node of nodes) visit(node);
  return parts.join("").replace(/\s+/g, " ").trim();
}

/** Cut at a word boundary, with an ellipsis, for meta descriptions. */
export function truncate(text: string, length: number = DESCRIPTION_LENGTH): string {
  if (text.length <= length) return text;
  const cut = text.slice(0, length - 1);
  const space = cut.lastIndexOf(" ");
  return `${(space > length / 2 ? cut.slice(0, space) : cut).trimEnd()}…`;
}

/** 4500050 paise -> "45000.50", the decimal string schema.org prices use. */
export function decimalPrice(amountMinor: number): string {
  return `${String(Math.trunc(amountMinor / 100))}.${String(amountMinor % 100).padStart(2, "0")}`;
}

export function absolute(siteUrl: string, path: string): string {
  return new URL(path, siteUrl).toString();
}

/**
 * Admin SEO overrides on top of defaults. A canonical URL set by the admin wins; `noindex`
 * keeps the page out of search engines while still letting them follow its links.
 */
export function withSeo(
  seo: Seo,
  defaults: { title: string; description: string; path: string },
): Metadata {
  const title = seo.meta_title ?? defaults.title;
  const description = seo.meta_description ?? defaults.description;
  const canonical = seo.canonical_url ?? defaults.path;
  return {
    title,
    description,
    alternates: { canonical },
    openGraph: { title, description, url: canonical },
    twitter: { card: "summary_large_image", title, description },
    ...(seo.noindex ? { robots: { index: false, follow: true } } : {}),
  };
}

// ---------------------------------------------------------------- JSON-LD

export function breadcrumbList(
  siteUrl: string,
  crumbs: readonly { name: string; path: string }[],
): JsonLdObject {
  return {
    "@context": "https://schema.org",
    "@type": "BreadcrumbList",
    itemListElement: crumbs.map((crumb, index) => ({
      "@type": "ListItem",
      position: index + 1,
      name: crumb.name,
      item: absolute(siteUrl, crumb.path),
    })),
  };
}

export function categoryCrumbs(
  categories: readonly NavCategory[],
): { name: string; path: string }[] {
  return [{ name: "Home", path: "/" }, ...categories.map((c) => ({ name: c.name, path: c.path }))];
}

export function organization(siteUrl: string, brand: string): JsonLdObject {
  return {
    "@context": "https://schema.org",
    "@type": "Organization",
    "@id": absolute(siteUrl, "/#organization"),
    name: brand,
    url: absolute(siteUrl, "/"),
  };
}

export function webSite(siteUrl: string, brand: string): JsonLdObject {
  return {
    "@context": "https://schema.org",
    "@type": "WebSite",
    "@id": absolute(siteUrl, "/#website"),
    name: brand,
    url: absolute(siteUrl, "/"),
    publisher: { "@id": absolute(siteUrl, "/#organization") },
    potentialAction: {
      "@type": "SearchAction",
      target: {
        "@type": "EntryPoint",
        urlTemplate: `${absolute(siteUrl, "/search")}?q={search_term_string}`,
      },
      "query-input": "required name=search_term_string",
    },
  };
}

export function productLd(siteUrl: string, brand: string, product: ProductPage): JsonLdObject {
  const url = absolute(siteUrl, product.path);
  const prices = product.variants.map((variant) => variant.price_minor);
  const low = prices.length === 0 ? product.price_minor : Math.min(...prices);
  const high = prices.length === 0 ? product.price_minor : Math.max(...prices);
  // Ready stock is in stock; made-to-order products state no availability rather than a
  // misleading one (inventory arrives with order operations, CP-8).
  const availability = product.is_ready_stock ? { availability: "https://schema.org/InStock" } : {};
  const offers: JsonLdObject =
    low === high
      ? {
          "@type": "Offer",
          url,
          price: decimalPrice(low),
          priceCurrency: product.currency,
          itemCondition: "https://schema.org/NewCondition",
          ...availability,
        }
      : {
          "@type": "AggregateOffer",
          url,
          lowPrice: decimalPrice(low),
          highPrice: decimalPrice(high),
          offerCount: prices.length,
          priceCurrency: product.currency,
          ...availability,
        };
  const sku = product.variants[0]?.sku;
  return {
    "@context": "https://schema.org",
    "@type": "Product",
    "@id": `${url}#product`,
    name: product.name,
    description: truncate(
      plainText(product.description) || (product.subtitle ?? product.name),
      500,
    ),
    url,
    image: product.images.map((image) => image.url),
    brand: { "@type": "Brand", name: brand },
    category: product.category.name,
    ...(sku === undefined ? {} : { sku }),
    offers,
    ...(product.rating === null
      ? {}
      : {
          aggregateRating: {
            "@type": "AggregateRating",
            ratingValue: product.rating.average,
            reviewCount: product.rating.count,
            bestRating: 5,
            worstRating: 1,
          },
        }),
  };
}

/** A journal post as a schema.org Article (the publisher is the store). */
export function articleLd(
  siteUrl: string,
  brand: string,
  post: { title: string; excerpt: string; url: string; published_at: string; updated_at: string },
): JsonLdObject {
  return {
    "@context": "https://schema.org",
    "@type": "Article",
    headline: post.title,
    description: post.excerpt,
    url: absolute(siteUrl, post.url),
    datePublished: post.published_at,
    dateModified: post.updated_at,
    publisher: { "@type": "Organization", name: brand, url: siteUrl },
  };
}
