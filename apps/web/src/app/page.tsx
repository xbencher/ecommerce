import { buttonClassName, Skeleton } from "@repo/ui";
import type { Metadata } from "next";
import Image from "next/image";
import Link from "next/link";
import { connection } from "next/server";
import { Fragment, Suspense, type ReactNode } from "react";

import { FeatureBanner } from "@/components/banner";
import { HeroCollage } from "@/components/hero-collage";
import { JsonLd } from "@/components/json-ld";
import { ProductGrid } from "@/components/product-grid";
import { env } from "@/env";
import { getHome, type HomePage as Home } from "@/lib/catalog";
import { getLiveStorefront, type PublicSection } from "@/lib/content";
import { storefrontHref } from "@/lib/routes";
import { organization, webSite } from "@/lib/seo";

export const metadata: Metadata = {
  title: { absolute: `${env.BRAND_NAME} — Bandanas, mufflers, handbags and T-shirts` },
  description: `${env.BRAND_NAME}: silk bandanas, cashmere mufflers, leather handbags and organic cotton T-shirts, ready to wear or made to order and personalised by our atelier.`,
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
    <section aria-labelledby="collections" className="flex scroll-mt-24 flex-col gap-10">
      <h2 id="collections" data-reveal="rise" className="text-4xl sm:text-5xl">
        {heading}
      </h2>
      <ul data-reveal-stagger className="grid gap-6 sm:grid-cols-2 lg:grid-cols-3">
        {home.categories.map((tile) => (
          <li key={tile.category.id} data-reveal="rise" className="flex flex-col gap-3">
            <Link
              href={storefrontHref(tile.category.path)}
              className="group flex flex-col gap-3 text-fg no-underline"
            >
              <span
                data-reveal="media"
                className="block aspect-[4/5] overflow-hidden rounded-2xl bg-surface-raised"
              >
                {tile.image === null ? null : (
                  // Decorative: the link text names the collection.
                  <Image
                    src={tile.image.url}
                    alt=""
                    width={tile.image.width}
                    height={tile.image.height}
                    sizes="(min-width: 1024px) 33vw, (min-width: 640px) 50vw, 100vw"
                    className="h-full w-full object-cover motion-safe:transition-[scale] motion-safe:duration-slow motion-safe:ease-standard motion-safe:group-hover:scale-105"
                  />
                )}
              </span>
              <span className="text-2xl font-semibold tracking-tight transition-colors duration-fast ease-standard group-hover:text-link">
                {tile.category.name}
              </span>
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
    <section aria-labelledby="new-arrivals" className="flex flex-col gap-10">
      <h2 id="new-arrivals" data-reveal="rise" className="text-4xl sm:text-5xl">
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
        <section aria-label={section.heading ?? banner.title} data-reveal="rise">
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
        <section aria-labelledby={id} className="flex flex-col gap-10">
          <div data-reveal="rise" className="flex flex-wrap items-end justify-between gap-4">
            <div className="flex max-w-2xl flex-col gap-2">
              <h2 id={id} className="text-4xl sm:text-5xl">
                {section.heading ?? collection.title}
              </h2>
              {collection.description.trim() === "" ? null : (
                <p className="text-fg-muted">{collection.description}</p>
              )}
            </div>
            <Link
              href={storefrontHref(collection.path)}
              className={buttonClassName({ variant: "secondary" })}
            >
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
        <Skeleton key={key} shape="block" className="aspect-[4/5] rounded-2xl" />
      ))}
    </div>
  );
}

/** Each word sits in a clipping line and rises into place, one after another. */
function RisingWords({ text }: { readonly text: string }): ReactNode {
  // The space sits between the clipped lines: inside an inline-block it would collapse.
  return text.split(/\s+/u).map((word, index) => (
    // Words can repeat, so the position is part of the key.
    <Fragment key={`${String(index)}-${word}`}>
      <span className="ui-line">
        <span className="ui-word">{word}</span>
      </span>{" "}
    </Fragment>
  ));
}

export default function HomePage(): ReactNode {
  return (
    <main
      id="main"
      className="mx-auto flex max-w-7xl flex-col gap-28 px-6 pt-6 pb-16 sm:gap-36 sm:pb-28"
    >
      <section
        aria-labelledby="hero"
        className="grid items-start gap-12 lg:grid-cols-[minmax(0,1.1fr)_minmax(0,1fr)]"
      >
        <div className="flex flex-col gap-8">
          <p className="ui-fade-in label-caps text-fg-muted">Ready to wear · Made to order</p>
          <h1 id="hero" className="text-6xl font-semibold tracking-tighter sm:text-8xl">
            <RisingWords text={env.BRAND_NAME} />
          </h1>
          <p className="ui-fade-in max-w-2xl text-xl text-fg-muted [--fade-delay:350ms] sm:text-2xl">
            Silk bandanas, cashmere mufflers, leather handbags and cotton tees — chosen from our
            collection or personalised by our atelier.
          </p>
          <div className="ui-fade-in flex flex-wrap gap-3 [--fade-delay:500ms]">
            <a href="#collections" className={buttonClassName({ size: "lg" })}>
              Shop the collection
            </a>
            <Link href="/search" className={buttonClassName({ variant: "secondary", size: "lg" })}>
              Search
            </Link>
          </div>
        </div>
        <Suspense
          fallback={<div aria-hidden="true" className="mx-auto aspect-square w-full max-w-xl" />}
        >
          <HeroCollage />
        </Suspense>
      </section>
      <Suspense fallback={<CollectionsLoading />}>
        <Collections />
      </Suspense>
      <JsonLd data={organization(env.SITE_URL, env.BRAND_NAME)} />
      <JsonLd data={webSite(env.SITE_URL, env.BRAND_NAME)} />
    </main>
  );
}
