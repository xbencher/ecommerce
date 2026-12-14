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
          className="inline-flex min-h-11 items-center text-fg no-underline hover:text-link"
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
          className="min-h-11 w-36 rounded-full border border-border-strong bg-transparent px-4 text-sm focus:w-52 motion-safe:transition-[width]"
        />
      </form>
    </search>
  );
}

export function SiteHeader(): ReactNode {
  return (
    <header className="border-b-2 border-fg bg-surface">
      <div className="mx-auto grid max-w-7xl grid-cols-[1fr_auto_1fr] items-center gap-3 px-4 py-3 sm:gap-6 sm:px-6">
        <nav aria-label="Collections" className="hidden md:block">
          <ul className="label-caps flex items-center gap-6">
            <Suspense fallback={null}>
              <CategoryLinks />
            </Suspense>
          </ul>
        </nav>
        {/* Small screens: a native disclosure, no JavaScript needed. */}
        <details className="relative md:hidden">
          <summary className="label-caps inline-flex min-h-11 cursor-pointer items-center">
            Menu
          </summary>
          <div className="absolute left-0 z-20 mt-2 flex w-64 flex-col gap-4 border-2 border-fg bg-surface p-5">
            <SearchForm id="menu-search" />
            <nav aria-label="Collections (menu)">
              <ul className="label-caps flex flex-col">
                <Suspense fallback={null}>
                  <CategoryLinks />
                </Suspense>
              </ul>
            </nav>
          </div>
        </details>
        <Link
          href="/"
          className="font-display text-2xl tracking-wide text-fg uppercase no-underline sm:text-4xl"
        >
          {env.BRAND_NAME}
        </Link>
        <div className="flex items-center justify-end gap-2 sm:gap-4">
          <div className="hidden lg:block">
            <SearchForm id="site-search" />
          </div>
          <Link
            href="/account"
            className="label-caps inline-flex min-h-11 items-center text-fg no-underline hover:text-link"
          >
            Account
          </Link>
          <Link
            href="/bag"
            className="label-caps inline-flex min-h-11 items-center rounded-full bg-fg px-3 text-surface sm:px-4 no-underline hover:bg-link"
          >
            Bag
            <Suspense fallback={null}>
              <BagCount />
            </Suspense>
          </Link>
        </div>
      </div>
    </header>
  );
}
