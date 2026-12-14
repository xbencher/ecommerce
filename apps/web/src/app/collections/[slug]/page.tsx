import type { Metadata } from "next";
import { notFound, permanentRedirect } from "next/navigation";
import type { ReactNode } from "react";

import { Breadcrumbs } from "@/components/breadcrumbs";
import { ProductGrid } from "@/components/product-grid";
import { env } from "@/env";
import { getRedirect } from "@/lib/catalog";
import { getCollection, isSlug, type CollectionPage } from "@/lib/content";
import { localPath, onSite } from "@/lib/routes";
import { truncate } from "@/lib/seo";

interface Props {
  readonly params: Promise<{ slug: string }>;
}

export function generateStaticParams(): { slug: string }[] {
  return [{ slug: "_" }];
}

async function load(slug: string): Promise<CollectionPage> {
  if (!isSlug(slug)) notFound();
  const page = await getCollection(slug);
  if (page === null) {
    const target = localPath((await getRedirect(`/collections/${slug}`)) ?? "");
    if (target === null) notFound();
    permanentRedirect(onSite(env.SITE_URL, target));
  }
  return page;
}

export async function generateMetadata(props: Props): Promise<Metadata> {
  const page = await load((await props.params).slug);
  const description = truncate(
    page.description.trim() === ""
      ? `${page.title}: a ${env.BRAND_NAME} edit of bandanas, mufflers and handbags.`
      : page.description,
  );
  return {
    title: page.title,
    description,
    alternates: { canonical: page.path },
    openGraph: { title: page.title, description, url: page.path },
  };
}

export default async function CollectionRoute(props: Props): Promise<ReactNode> {
  const page = await load((await props.params).slug);
  return (
    <main id="main" className="mx-auto flex max-w-7xl flex-col gap-10 px-6 pt-6 pb-10 sm:pb-14">
      <Breadcrumbs
        crumbs={[
          { name: "Home", path: "/" },
          { name: page.title, path: page.path },
        ]}
      />
      <header className="flex max-w-3xl flex-col gap-4">
        <h1 className="text-4xl sm:text-5xl">{page.title}</h1>
        {page.description.trim() === "" ? null : (
          <p className="text-lg text-fg-muted">{page.description}</p>
        )}
      </header>
      {page.products.length === 0 ? (
        <p className="text-lg text-fg-muted">
          This edit is being prepared. Please visit again soon.
        </p>
      ) : (
        <ProductGrid products={page.products} label={page.title} priorityFirst />
      )}
    </main>
  );
}
