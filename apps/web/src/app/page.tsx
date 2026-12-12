import { Skeleton } from "@repo/ui";
import type { Metadata } from "next";
import Image from "next/image";
import Link from "next/link";
import { connection } from "next/server";
import { Suspense, type ReactNode } from "react";

import { FeatureBanner } from "@/components/banner";
import { JsonLd } from "@/components/json-ld";
import { ProductGrid } from "@/components/product-grid";
import { env } from "@/env";
import { getHome, type HomePage as Home } from "@/lib/catalog";
import { getLiveStorefront, type PublicSection } from "@/lib/content";
import { storefrontHref } from "@/lib/routes";
import { organization, webSite } from "@/lib/seo";

export const metadata: Metadata = {
  title: { absolute: `${env.BRAND_NAME} — Bandanas, mufflers and handbags` },
  description: `${env.BRAND_NAME}: silk bandanas, cashmere mufflers and leather handbags, ready to wear or made to order and personalised by our atelier.`,
  alternates: { canonical: "/" },
};

/** The category tiles. */
function Categories({
  home,
  heading,
}: {
  readonly home: Home;
  readonly heading: string;
}): ReactNode {
  if (home.categories.length === 0) return null;
  return (
    <section aria-labelledby="collections" className="flex flex-col gap-8">
      <h2 id="collections" className="text-3xl">
        {heading}
      </h2>
      <ul className="grid gap-6 sm:grid-cols-2 lg:grid-cols-3">
        {home.categories.map((tile) => (
          <li key={tile.category.id} className="flex flex-col gap-3">
            <Link
              href={storefrontHref(tile.category.path)}
              className="group flex flex-col gap-3 text-fg no-underline"
            >
              <span className="block aspect-[4/5] overflow-hidden bg-surface-raised">
                {tile.image === null ? null : (
                  // Decorative: the link text names the collection.
                  <Image
                    src={tile.image.url}
                    alt=""
                    width={tile.image.width}
                    height={tile.image.height}
                    sizes="(min-width: 1024px) 33vw, (min-width: 640px) 50vw, 100vw"
                    className="h-full w-full object-cover motion-safe:transition-transform motion-safe:duration-slow group-hover:scale-[1.03]"
                  />
                )}
              </span>
              <span className="font-display text-2xl">{tile.category.name}</span>
              <span className="text-sm text-fg-muted">
                {tile.product_count} {tile.product_count === 1 ? "piece" : "pieces"}
              </span>
            </Link>
          </li>
        ))}
      </ul>
    </section>
  );
}

function NewArrivals({
  home,
  heading,
}: {
  readonly home: Home;
  readonly heading: string;
}): ReactNode {
  if (home.new_arrivals.length === 0) return null;
  return (
    <section aria-labelledby="new-arrivals" className="flex flex-col gap-8">
      <h2 id="new-arrivals" className="text-3xl">
        {heading}
      </h2>
      <ProductGrid products={home.new_arrivals} label={heading} />
    </section>
  );
}

/** Used until the homepage is arranged in the admin. */
const DEFAULT_LAYOUT: readonly PublicSection[] = [
  { kind: "categories", heading: null, banner: null, collection: null },
  { kind: "new_arrivals", heading: null, banner: null, collection: null },
];

function Section({
  section,
  index,
  home,
  first,
}: {
  readonly section: PublicSection;
  readonly index: number;
  readonly home: Home;
  readonly first: boolean;
}): ReactNode {
  switch (section.kind) {
    case "hero":
    case "editorial": {
      const { banner } = section;
      if (banner === null) return null;
      return (
        <section aria-label={section.heading ?? banner.title}>
          <FeatureBanner banner={banner} headingLevel={2} priority={first} />
        </section>
      );
    }
    case "categories":
      return <Categories home={home} heading={section.heading ?? "Collections"} />;
    case "new_arrivals":
      return <NewArrivals home={home} heading={section.heading ?? "New arrivals"} />;
    case "featured_collection": {
      const { collection } = section;
      if (collection === null || collection.products.length === 0) return null;
      const id = `featured-${String(index)}`;
      return (
        <section aria-labelledby={id} className="flex flex-col gap-8">
          <div className="flex flex-wrap items-end justify-between gap-4">
            <div className="flex max-w-2xl flex-col gap-2">
              <h2 id={id} className="text-3xl">
                {section.heading ?? collection.title}
              </h2>
              {collection.description.trim() === "" ? null : (
                <p className="text-fg-muted">{collection.description}</p>
              )}
            </div>
            <Link href={storefrontHref(collection.path)} className="label-caps">
              See the edit
            </Link>
          </div>
          <ProductGrid products={collection.products} label={collection.title} />
        </section>
      );
    }
  }
}

/** The arranged sections, read at request time from the tagged caches. */
async function Collections(): Promise<ReactNode> {
  await connection();
  const [home, content] = await Promise.all([getHome(), getLiveStorefront()]);
  const layout = content.sections.length === 0 ? DEFAULT_LAYOUT : content.sections;
  return layout.map((section, index) => (
    // Sections are in saved order and a kind may repeat: position is the identity.
    <Section key={index} section={section} index={index} home={home} first={index === 0} />
  ));
}

function CollectionsLoading(): ReactNode {
  return (
    <div aria-busy="true" className="grid gap-6 sm:grid-cols-2 lg:grid-cols-3">
      <p className="sr-only" role="status">
        Loading collections
      </p>
      {[0, 1, 2].map((key) => (
        <Skeleton key={key} shape="block" className="aspect-[4/5]" />
      ))}
    </div>
  );
}

export default function HomePage(): ReactNode {
  return (
    <main id="main" className="mx-auto flex max-w-7xl flex-col gap-20 px-6 py-16 sm:py-24">
      <section aria-labelledby="hero" className="flex max-w-3xl flex-col gap-6">
        <p className="label-caps text-fg-muted">Ready to wear · Made to order</p>
        <h1 id="hero" className="text-5xl sm:text-7xl">
          {env.BRAND_NAME}
        </h1>
        <p className="text-lg text-fg-muted">
          Silk bandanas, cashmere mufflers and leather handbags — chosen from our collection or
          personalised by our atelier.
        </p>
      </section>
      <Suspense fallback={<CollectionsLoading />}>
        <Collections />
      </Suspense>
      <JsonLd data={organization(env.SITE_URL, env.BRAND_NAME)} />
      <JsonLd data={webSite(env.SITE_URL, env.BRAND_NAME)} />
    </main>
  );
}
