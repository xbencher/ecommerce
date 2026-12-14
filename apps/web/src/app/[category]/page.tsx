import { Skeleton } from "@repo/ui";
import type { Metadata } from "next";
import Link from "next/link";
import { notFound, permanentRedirect } from "next/navigation";
import { Suspense, type ReactNode } from "react";

import { Breadcrumbs } from "@/components/breadcrumbs";
import { CategoryHero } from "@/components/category-hero";
import { ActiveFilters, ListingFilters } from "@/components/listing-filters";
import { Pagination } from "@/components/pagination";
import { ProductGrid } from "@/components/product-grid";
import { env } from "@/env";
import { getCategoryPage, getRedirect, type CategoryPage } from "@/lib/catalog";
import { apiQuery, isRefined, listingHref, parseListing, type SearchParams } from "@/lib/listing";
import { localPath, onSite, storefrontHref } from "@/lib/routes";
import { categoryCrumbs, truncate, withSeo } from "@/lib/seo";

interface CategoryProps {
  readonly params: Promise<{ category: string }>;
  readonly searchParams: Promise<SearchParams>;
}

const SLUG = /^[a-z0-9]+(-[a-z0-9]+)*$/;
/** Not a valid slug, so it never names a category (see generateStaticParams). */
const PLACEHOLDER = "_";
const UNREFINED = apiQuery(parseListing({}));

/**
 * Builds never call the API: the placeholder gives the route its shell. Each category's shell
 * (heading, breadcrumbs, existence) renders on its first request and is cached under its tags,
 * so an unknown slug is a real 404 and a moved one a real permanent redirect. Only the listing,
 * which depends on the query string, streams in per request.
 */
export function generateStaticParams(): { category: string }[] {
  return [{ category: PLACEHOLDER }];
}

/** The category for this URL, following a moved slug with a permanent redirect. */
async function load(slug: string): Promise<CategoryPage> {
  if (!SLUG.test(slug)) notFound();
  const page = await getCategoryPage(slug, UNREFINED);
  if (page === null) {
    const target = localPath((await getRedirect(`/${slug}`)) ?? "");
    if (target === null) notFound();
    permanentRedirect(onSite(env.SITE_URL, target));
  }
  return page;
}

export async function generateMetadata(props: CategoryProps): Promise<Metadata> {
  const { category: slug } = await props.params;
  const page = await load(slug);
  const { category } = page;
  // Depends on the slug only, so it is part of the cached shell. Filtered, sorted and later
  // pages are marked noindex by the proxy (lib/indexing.ts) and share this canonical.
  return withSeo(page.seo, {
    title: category.name,
    description: truncate(
      page.description.trim() === ""
        ? `Discover ${category.name} by ${env.BRAND_NAME}: ${String(page.total)} pieces, ready to wear or made to order.`
        : page.description,
    ),
    path: category.path,
  });
}

async function Listing({
  slug,
  searchParams,
}: {
  readonly slug: string;
  readonly searchParams: Promise<SearchParams>;
}): Promise<ReactNode> {
  const listing = parseListing(await searchParams);
  const page = await getCategoryPage(slug, apiQuery(listing));
  if (page === null) notFound();
  const { category } = page;
  const pages = Math.max(1, Math.ceil(page.total / page.page_size));
  const refined = isRefined(listing);
  return (
    <div className="grid gap-10 lg:grid-cols-[16rem_1fr]">
      <aside aria-label="Filters">
        <ListingFilters page={page} listing={listing} />
      </aside>
      <section aria-labelledby="results" className="flex flex-col gap-8">
        <div className="flex flex-col gap-4">
          <h2 id="results" className="label-caps scroll-mt-28 text-fg-muted">
            {page.total} {page.total === 1 ? "piece" : "pieces"}
          </h2>
          <ActiveFilters page={page} listing={listing} />
        </div>
        {page.products.length === 0 ? (
          <div className="flex flex-col items-start gap-4 rounded-2xl border border-border-subtle p-8">
            <p className="text-lg">
              {refined
                ? "Nothing matches these filters."
                : page.total > 0
                  ? "This page is past the end of the collection."
                  : "This collection is being prepared. Please visit again soon."}
            </p>
            {refined || page.total > 0 ? (
              <Link href={storefrontHref(category.path)}>See all {category.name}</Link>
            ) : (
              <Link href="/">Explore other collections</Link>
            )}
          </div>
        ) : (
          <ProductGrid products={page.products} label={category.name} />
        )}
        <Pagination
          page={listing.page}
          pages={pages}
          href={(target) => listingHref(category.path, listing, { page: target })}
        />
      </section>
    </div>
  );
}

function ListingLoading(): ReactNode {
  return (
    <div aria-busy="true" className="grid gap-10 lg:grid-cols-[16rem_1fr]">
      <p className="sr-only" role="status">
        Loading the collection
      </p>
      <div className="hidden flex-col gap-4 lg:flex">
        {[0, 1, 2, 3].map((key) => (
          <Skeleton key={key} className="h-6 w-full" />
        ))}
      </div>
      <div className="grid grid-cols-2 gap-x-4 gap-y-10 md:grid-cols-3 xl:grid-cols-4">
        {[0, 1, 2, 3, 4, 5].map((key) => (
          <Skeleton key={key} shape="block" className="aspect-[4/5]" />
        ))}
      </div>
    </div>
  );
}

export default async function CategoryRoute(props: CategoryProps): Promise<ReactNode> {
  const { category: slug } = await props.params;
  const page = await load(slug);
  const { category } = page;
  return (
    <main
      id="main"
      className="mx-auto flex max-w-7xl flex-col gap-12 overflow-x-clip px-6 pt-6 pb-10 sm:gap-16 sm:pb-14"
    >
      <Breadcrumbs crumbs={categoryCrumbs(page.breadcrumbs)} />
      <CategoryHero
        name={category.name}
        description={page.description}
        total={page.total}
        brand={env.BRAND_NAME}
        products={page.products}
      >
        {page.children.length === 0 ? null : (
          <nav aria-label={`Within ${category.name}`}>
            <ul className="flex flex-wrap gap-2">
              {page.children.map((child) => (
                <li key={child.id}>
                  <Link
                    href={storefrontHref(child.path)}
                    className="inline-flex min-h-11 items-center rounded-full border border-border-subtle px-4 text-sm text-fg no-underline transition-colors duration-fast ease-standard hover:border-primary hover:text-link"
                  >
                    {child.name}
                  </Link>
                </li>
              ))}
            </ul>
          </nav>
        )}
      </CategoryHero>
      <Suspense fallback={<ListingLoading />}>
        <Listing slug={slug} searchParams={props.searchParams} />
      </Suspense>
    </main>
  );
}
