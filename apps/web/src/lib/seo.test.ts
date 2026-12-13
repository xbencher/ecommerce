import { describe, expect, it } from "vitest";

import type { ProductPage, RichNode } from "./catalog.ts";
import {
  breadcrumbList,
  decimalPrice,
  plainText,
  productLd,
  truncate,
  webSite,
  withSeo,
} from "./seo.ts";

const SITE = "https://shop.example";

function text(value: string): RichNode {
  return { type: "text", text: value, children: [] };
}

const category = {
  id: "0193b3c0-0000-7000-8000-000000000001",
  parent_id: null,
  slug: "bandanas",
  name: "Bandanas",
  path: "/bandanas",
};

function product(overrides: Partial<ProductPage> = {}): ProductPage {
  return {
    id: "0193b3c0-0000-7000-8000-000000000002",
    slug: "silk-paisley-noir",
    path: "/bandanas/silk-paisley-noir",
    category,
    breadcrumbs: [category],
    name: "Silk Paisley Noir",
    subtitle: null,
    description: [{ type: "paragraph", children: [text("Hand-rolled "), text("silk twill.")] }],
    care: [],
    size_guide: [],
    currency: "INR",
    price_minor: 450_000,
    compare_at_price_minor: null,
    is_ready_stock: true,
    is_customizable: false,
    lead_time_days: 0,
    variants: [],
    attributes: [],
    images: [
      { url: "https://media.example/a.jpg", alt: "", width: 800, height: 1000, variant_id: null },
    ],
    card_image_url: "https://media.example/a.jpg",
    related: [],
    rating: null,
    seo: {
      meta_title: null,
      meta_description: null,
      canonical_url: null,
      noindex: false,
      og_image_url: null,
    },
    published_at: null,
    updated_at: "2026-12-01T00:00:00Z",
    ...overrides,
  };
}

describe("text helpers", () => {
  it("flattens rich text and trims descriptions on a word boundary", () => {
    expect(plainText(product().description)).toBe("Hand-rolled silk twill.");
    const cut = truncate("word ".repeat(60), 30);
    expect(cut.length).toBeLessThanOrEqual(30);
    expect(cut.endsWith("…")).toBe(true);
  });

  it("formats paise as a decimal price", () => {
    expect(decimalPrice(450_005)).toBe("4500.05");
    expect(decimalPrice(99)).toBe("0.99");
  });
});

describe("withSeo", () => {
  const defaults = { title: "Noir", description: "A bandana.", path: "/bandanas/noir" };

  it("uses defaults, with the path as canonical", () => {
    const seo = product().seo;
    expect(withSeo(seo, defaults)).toMatchObject({
      title: "Noir",
      alternates: { canonical: "/bandanas/noir" },
    });
    expect(withSeo(seo, defaults).robots).toBeUndefined();
  });

  it("lets admin overrides win and honours noindex", () => {
    const metadata = withSeo(
      {
        meta_title: "T",
        meta_description: "D",
        canonical_url: "https://x.example/c",
        noindex: true,
        og_image_url: null,
      },
      defaults,
    );
    expect(metadata).toMatchObject({
      title: "T",
      description: "D",
      alternates: { canonical: "https://x.example/c" },
      robots: { index: false, follow: true },
    });
  });
});

describe("JSON-LD", () => {
  it("numbers breadcrumbs with absolute URLs", () => {
    expect(
      breadcrumbList(SITE, [
        { name: "Home", path: "/" },
        { name: "Bandanas", path: "/bandanas" },
      ]),
    ).toMatchObject({
      itemListElement: [
        { position: 1, item: "https://shop.example/" },
        { position: 2, item: "https://shop.example/bandanas" },
      ],
    });
  });

  it("declares the site search action", () => {
    expect(webSite(SITE, "Maison")).toMatchObject({
      potentialAction: {
        target: { urlTemplate: "https://shop.example/search?q={search_term_string}" },
      },
    });
  });

  it("describes a single-price product as an Offer in stock, without a rating", () => {
    const ld = productLd(SITE, "Maison", product());
    expect(ld).toMatchObject({
      "@type": "Product",
      url: "https://shop.example/bandanas/silk-paisley-noir",
      offers: {
        "@type": "Offer",
        price: "4500.00",
        priceCurrency: "INR",
        availability: "https://schema.org/InStock",
      },
    });
    expect(ld["aggregateRating"]).toBeUndefined();
  });

  it("uses an AggregateOffer for a price range and adds the rating", () => {
    const variant = { compare_at_price_minor: null, options: [] };
    const ld = productLd(
      SITE,
      "Maison",
      product({
        is_ready_stock: false,
        variants: [
          {
            ...variant,
            id: "0193b3c0-0000-7000-8000-000000000003",
            sku: "A",
            price_minor: 400_000,
          },
          {
            ...variant,
            id: "0193b3c0-0000-7000-8000-000000000004",
            sku: "B",
            price_minor: 500_000,
          },
        ],
        rating: { average: 4.5, count: 12 },
      }),
    );
    expect(ld).toMatchObject({
      sku: "A",
      offers: {
        "@type": "AggregateOffer",
        lowPrice: "4000.00",
        highPrice: "5000.00",
        offerCount: 2,
      },
      aggregateRating: { ratingValue: 4.5, reviewCount: 12 },
    });
    expect(ld["offers"]).not.toHaveProperty("availability");
  });
});
