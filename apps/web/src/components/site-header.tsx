import Link from "next/link";
import { connection } from "next/server";
import { Suspense, type ReactNode } from "react";

import { env } from "@/env";
import { bagCount } from "@/lib/bag";
import { getNavigation } from "@/lib/catalog";
import { storefrontHref } from "@/lib/routes";

/**
 * Category links come from the catalog at request time (from the tagged cache, not the API
 * each time): builds stay independent of the API, and a renamed category shows at once.
 */
async function CategoryLinks(): Promise<ReactNode> {
  await connection();
  const nav = await getNavigation();
  const top = nav.categories.filter((category) => category.parent_id === null);
  return top.map((category) => {
    return (
      <li key={category.id}>
        <Link
          href={storefrontHref(category.path)}
          className="inline-flex min-h-11 items-center text-fg no-underline"
        >
          {category.name}
        </Link>
      </li>
    );
  });
}

/** Per visitor, so streamed into the cached shell; reads the API's cached count. */
async function BagCount(): Promise<ReactNode> {
  const count = await bagCount();
  return (
    <>
      <span className="sr-only">, {count === 1 ? "1 item" : `${String(count)} items`}</span>
      {count === 0 ? null : (
        <span aria-hidden="true" className="ml-1 tabular-nums">
          ({count})
        </span>
      )}
    </>
  );
}

function SearchForm({ id }: { readonly id: string }): ReactNode {
  return (
    <search>
      <form action="/search" method="get" className="flex items-center gap-2">
        <label htmlFor={id} className="sr-only">
          Search the collection
        </label>
        <input
          id={id}
          type="search"
          name="q"
          required
          minLength={2}
          maxLength={100}
          placeholder="Search"
          className="min-h-11 w-40 border-b border-border-strong bg-transparent px-1 text-sm focus:w-56 motion-safe:transition-[width]"
        />
      </form>
    </search>
  );
}

export function SiteHeader(): ReactNode {
  return (
    <header className="border-b border-border">
      <div className="mx-auto flex max-w-7xl items-center justify-between gap-6 px-6 py-4">
        <Link href="/" className="font-display text-2xl text-fg no-underline">
          {env.BRAND_NAME}
        </Link>
        <nav aria-label="Collections" className="hidden md:block">
          <ul className="label-caps flex items-center gap-8">
            <Suspense fallback={null}>
              <CategoryLinks />
            </Suspense>
          </ul>
        </nav>
        <div className="flex items-center gap-4">
          <div className="hidden sm:block">
            <SearchForm id="site-search" />
          </div>
          <Link
            href="/account"
            className="label-caps inline-flex min-h-11 items-center no-underline"
          >
            Account
          </Link>
          <Link href="/bag" className="label-caps inline-flex min-h-11 items-center no-underline">
            Bag
            <Suspense fallback={null}>
              <BagCount />
            </Suspense>
          </Link>
          {/* Small screens: a native disclosure, no JavaScript needed. */}
          <details className="relative md:hidden">
            <summary className="label-caps inline-flex min-h-11 cursor-pointer items-center">
              Menu
            </summary>
            <div className="absolute right-0 z-20 mt-2 flex w-64 flex-col gap-4 border border-border bg-surface p-5 shadow-lg">
              <SearchForm id="menu-search" />
              <nav aria-label="Collections (menu)">
                <ul className="flex flex-col">
                  <Suspense fallback={null}>
                    <CategoryLinks />
                  </Suspense>
                </ul>
              </nav>
            </div>
          </details>
        </div>
      </div>
    </header>
  );
}
