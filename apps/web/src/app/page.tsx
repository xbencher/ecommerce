import { Skeleton } from "@repo/ui";
import type { Metadata } from "next";
import Image from "next/image";
import Link from "next/link";
import { connection } from "next/server";
import { Suspense, type ReactNode } from "react";

import { JsonLd } from "@/components/json-ld";
import { ProductGrid } from "@/components/product-grid";
import { env } from "@/env";
import { getHome } from "@/lib/catalog";
import { storefrontHref } from "@/lib/routes";
import { organization, webSite } from "@/lib/seo";

export const metadata: Metadata = {
  title: { absolute: `${env.BRAND_NAME} — Bandanas, mufflers and handbags` },
  description: `${env.BRAND_NAME}: silk bandanas, cashmere mufflers and leather handbags, ready to wear or made to order and personalised by our atelier.`,
  alternates: { canonical: "/" },
};

/** Collections and new arrivals, read at request time from the tagged catalog cache. */
async function Collections(): Promise<ReactNode> {
  await connection();
  const home = await getHome();
  return (
    <>
      {home.categories.length === 0 ? null : (
        <section aria-labelledby="collections" className="flex flex-col gap-8">
          <h2 id="collections" className="text-3xl">
            Collections
          </h2>
          <ul className="grid gap-6 sm:grid-cols-2 lg:grid-cols-3">
            {home.categories.map((tile) => {
              return (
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
              );
            })}
          </ul>
        </section>
      )}
      {home.new_arrivals.length === 0 ? null : (
        <section aria-labelledby="new-arrivals" className="flex flex-col gap-8">
          <h2 id="new-arrivals" className="text-3xl">
            New arrivals
          </h2>
          <ProductGrid products={home.new_arrivals} label="New arrivals" />
        </section>
      )}
    </>
  );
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
