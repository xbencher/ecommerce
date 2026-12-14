import { Skeleton } from "@repo/ui";
import type { Metadata } from "next";
import Image from "next/image";
import Link from "next/link";
import { connection } from "next/server";
import { Suspense, type ReactNode } from "react";

import { FeatureBanner } from "@/components/banner";
import { JsonLd } from "@/components/json-ld";
import { ProductGrid } from "@/components/product-grid";
import {
  CIRCLE_LINK,
  CircleLink,
  PlaceholderArt,
  silhouetteFor,
  Strip,
  type Silhouette,
} from "@/components/street";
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

type Tile = Home["categories"][number];

/** A tile's photo, or the outline artwork until one is uploaded in the admin. */
function TileArt({
  tile,
  tone,
  sizes,
  priority = false,
}: {
  readonly tile: Tile;
  readonly tone: number;
  readonly sizes: string;
  readonly priority?: boolean;
}): ReactNode {
  if (tile.image === null) {
    return (
      <PlaceholderArt
        silhouette={silhouetteFor(tile.category.path)}
        tone={tone}
        className="h-full w-full"
      />
    );
  }
  return (
    // Decorative: the link or heading beside it names the collection.
    <Image
      src={tile.image.url}
      alt=""
      width={tile.image.width}
      height={tile.image.height}
      sizes={sizes}
      preload={priority}
      className="h-full w-full object-cover"
    />
  );
}

/** Three tilted frames beside the hero words; outlines until photos arrive. */
function HeroFrames({ tiles }: { readonly tiles: readonly (Tile | Silhouette)[] }): ReactNode {
  const frames = [
    "left-0 top-10 w-[46%] -rotate-3",
    "right-0 top-0 w-[46%] rotate-2",
    "left-[24%] bottom-0 w-[48%] -rotate-1 z-10",
  ];
  return (
    <div aria-hidden="true" className="relative mx-auto aspect-square w-full max-w-xl">
      {frames.map((frame, index) => {
        const item = tiles[index] ?? "scarf";
        return (
          <div
            key={frame}
            className={`absolute aspect-[4/5] overflow-hidden border-4 border-fg bg-surface-raised ${frame}`}
          >
            {typeof item === "string" ? (
              <PlaceholderArt silhouette={item} tone={index} className="h-full w-full" />
            ) : (
              <TileArt
                tile={item}
                tone={index}
                sizes="(min-width: 1024px) 22vw, 45vw"
                priority={index === 0}
              />
            )}
          </div>
        );
      })}
    </div>
  );
}

const PLACEHOLDER_FRAMES: readonly Silhouette[] = ["scarf", "muffler", "bag"];

async function HeroCollage(): Promise<ReactNode> {
  await connection();
  const home = await getHome();
  const tiles = home.categories.slice(0, 3);
  return <HeroFrames tiles={tiles.length === 0 ? PLACEHOLDER_FRAMES : tiles} />;
}

/** Figures worked out from the live catalog: nothing here is made up. */
function Stats({ home }: { readonly home: Home }): ReactNode {
  const pieces = home.categories.reduce((sum, tile) => sum + tile.product_count, 0);
  const stats = [
    {
      value: String(pieces),
      label: pieces === 1 ? "Piece to choose from" : "Pieces to choose from",
    },
    {
      value: String(home.categories.length),
      label: home.categories.length === 1 ? "Collection" : "Collections",
    },
    { value: "1 of 1", label: "Every personalised piece" },
  ];
  return (
    <section
      aria-label="The collection in numbers"
      data-theme="ink"
      className="mx-[calc(50%-50vw)] bg-surface px-6 py-14 text-fg"
    >
      <dl className="mx-auto grid max-w-7xl gap-10 sm:grid-cols-3">
        {stats.map((stat) => (
          <div
            key={stat.label}
            className="flex flex-col-reverse gap-2 border-l-4 border-accent pl-5"
          >
            <dt className="label-caps text-fg-muted">{stat.label}</dt>
            <dd className="font-display text-6xl uppercase sm:text-7xl">{stat.value}</dd>
          </div>
        ))}
      </dl>
    </section>
  );
}

/** Collections as a big list beside a collage. */
function Categories({
  home,
  heading,
}: {
  readonly home: Home;
  readonly heading: string;
}): ReactNode {
  if (home.categories.length === 0) return null;
  return (
    <>
      <Stats home={home} />
      <section aria-labelledby="collections" className="grid items-center gap-12 lg:grid-cols-2">
        <div className="flex flex-col gap-8">
          <h2 id="collections" className="text-6xl sm:text-8xl">
            {heading}
          </h2>
          <ul className="flex flex-col border-t-2 border-fg">
            {home.categories.map((tile) => (
              <li key={tile.category.id} className="border-b-2 border-fg">
                <Link
                  href={storefrontHref(tile.category.path)}
                  className="group flex min-h-20 items-center justify-between gap-6 py-4 text-fg no-underline"
                >
                  <span className="font-display text-4xl uppercase group-hover:text-link sm:text-5xl">
                    {tile.category.name}
                  </span>
                  <span className="flex items-center gap-4">
                    <span className="text-sm text-fg-muted">
                      {tile.product_count} {tile.product_count === 1 ? "piece" : "pieces"}
                    </span>
                    <span
                      aria-hidden="true"
                      className="inline-flex size-12 items-center justify-center rounded-full border-2 border-fg text-xl motion-safe:transition-colors group-hover:border-accent group-hover:bg-accent group-hover:text-on-accent"
                    >
                      →
                    </span>
                  </span>
                </Link>
              </li>
            ))}
          </ul>
        </div>
        <ul aria-hidden="true" className="grid grid-cols-2 gap-4">
          {home.categories.slice(0, 4).map((tile, index) => (
            <li
              key={tile.category.id}
              className={`aspect-[4/5] overflow-hidden bg-surface-raised ${index % 2 === 1 ? "translate-y-8" : ""}`}
            >
              <TileArt tile={tile} tone={index + 1} sizes="(min-width: 1024px) 25vw, 50vw" />
            </li>
          ))}
        </ul>
      </section>
    </>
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
  const chip =
    "label-caps inline-flex min-h-11 items-center rounded-full border-2 border-fg px-5 no-underline";
  return (
    <section aria-labelledby="just-dropped" className="flex scroll-mt-8 flex-col gap-8">
      <div className="flex flex-wrap items-end justify-between gap-6">
        <h2 id="just-dropped" className="text-6xl sm:text-8xl">
          {heading}
        </h2>
        <nav aria-label="Shop by collection">
          <ul className="flex flex-wrap gap-3">
            <li>
              <span aria-current="true" className={`${chip} bg-fg text-surface`}>
                All
              </span>
            </li>
            {home.categories.map((tile) => (
              <li key={tile.category.id}>
                <Link
                  href={storefrontHref(tile.category.path)}
                  className={`${chip} text-fg hover:border-accent hover:bg-accent hover:text-on-accent`}
                >
                  {tile.category.name}
                </Link>
              </li>
            ))}
          </ul>
        </nav>
      </div>
      <ProductGrid products={home.new_arrivals} label={heading} />
    </section>
  );
}

/** Used until the homepage is arranged in the admin. */
const DEFAULT_LAYOUT: readonly PublicSection[] = [
  { kind: "new_arrivals", heading: null, banner: null, collection: null },
  { kind: "categories", heading: null, banner: null, collection: null },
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
      return <Categories home={home} heading={section.heading ?? "Find your style"} />;
    case "new_arrivals":
      return <NewArrivals home={home} heading={section.heading ?? "Just dropped"} />;
    case "featured_collection": {
      const { collection } = section;
      if (collection === null || collection.products.length === 0) return null;
      const id = `featured-${String(index)}`;
      return (
        <section aria-labelledby={id} className="flex flex-col gap-8">
          <div className="flex flex-wrap items-end justify-between gap-4">
            <div className="flex max-w-2xl flex-col gap-2">
              <h2 id={id} className="text-6xl sm:text-7xl">
                {section.heading ?? collection.title}
              </h2>
              {collection.description.trim() === "" ? null : (
                <p className="text-fg-muted">{collection.description}</p>
              )}
            </div>
            <CircleLink href={storefrontHref(collection.path)}>See the edit</CircleLink>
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
    <main id="main" className="mx-auto flex max-w-7xl flex-col gap-24 px-6 pt-10 pb-16 sm:pt-16">
      <section aria-labelledby="hero" className="grid items-center gap-12 lg:grid-cols-[1.1fr_1fr]">
        <div className="flex flex-col gap-8">
          <p className="label-caps text-fg-muted">Ready to wear · Made to order</p>
          <h1 id="hero" className="text-[clamp(4rem,11vw,9.5rem)] leading-[0.88]">
            Wear it <span className="block text-accent">your way</span>
          </h1>
          <div className="flex flex-wrap items-center gap-8">
            <p className="max-w-sm text-lg text-fg-muted">
              Silk bandanas, cashmere mufflers and leather handbags. Pick one as it is, or make it
              yours with your colours, your photo and your initials.
            </p>
            <a href="#just-dropped" className={CIRCLE_LINK}>
              Shop the drop
            </a>
          </div>
        </div>
        <Suspense fallback={<HeroFrames tiles={PLACEHOLDER_FRAMES} />}>
          <HeroCollage />
        </Suspense>
      </section>
      <Strip words={["New drop just landed", "Personalise it", "Made to order", env.BRAND_NAME]} />
      <Suspense fallback={<CollectionsLoading />}>
        <Collections />
      </Suspense>
      <JsonLd data={organization(env.SITE_URL, env.BRAND_NAME)} />
      <JsonLd data={webSite(env.SITE_URL, env.BRAND_NAME)} />
    </main>
  );
}
