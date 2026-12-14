import { Skeleton } from "@repo/ui";
import type { Metadata } from "next";
import Link from "next/link";
import { Suspense, type ReactNode } from "react";

import { Pagination } from "@/components/pagination";
import { ProductGrid } from "@/components/product-grid";
import { searchProducts } from "@/lib/catalog";
import type { SearchParams } from "@/lib/listing";

export const metadata: Metadata = {
  title: "Search",
  description: "Search the collection by name, material, colour or style.",
  alternates: { canonical: "/search" },
  // Result pages are not landing pages: kept out of the index, links still followed.
  robots: { index: false, follow: true },
};

interface SearchProps {
  readonly searchParams: Promise<SearchParams>;
}

const MAX_PAGE = 20;

function first(value: string | string[] | undefined): string {
  return (Array.isArray(value) ? value[0] : value) ?? "";
}

function searchHref(query: string, page: number): string {
  const params = new URLSearchParams({ q: query });
  if (page > 1) params.set("page", String(page));
  return `/search?${params.toString()}`;
}

async function Results({ searchParams }: SearchProps): Promise<ReactNode> {
  const params = await searchParams;
  const query = first(params["q"]).trim().slice(0, 100);
  const requested = Number.parseInt(first(params["page"]), 10);
  const page =
    Number.isInteger(requested) && requested >= 1 && requested <= MAX_PAGE ? requested : 1;
  if (query.length < 2) {
    return <p className="text-fg-muted">Enter at least two characters to search the collection.</p>;
  }
  const results = await searchProducts(query, page);
  const pages = Math.min(MAX_PAGE, Math.max(1, Math.ceil(results.total / results.page_size)));
  return (
    <section aria-labelledby="results" className="flex flex-col gap-8">
      <h2 id="results" className="label-caps text-fg-muted">
        <span role="status">
          {results.total} {results.total === 1 ? "result" : "results"} for “{results.query}”
        </span>
      </h2>
      {results.products.length === 0 ? (
        <div className="flex flex-col items-start gap-4 border border-border p-8">
          <p className="text-lg">No pieces match your search.</p>
          <p className="text-fg-muted">
            Try a different spelling, a material such as silk, or a colour.
          </p>
          <Link href="/">Explore the collections</Link>
        </div>
      ) : (
        <ProductGrid
          products={results.products}
          label={`Results for ${results.query}`}
          priorityFirst
        />
      )}
      <Pagination page={page} pages={pages} href={(target) => searchHref(query, target)} />
    </section>
  );
}

function ResultsLoading(): ReactNode {
  return (
    <div
      aria-busy="true"
      className="grid grid-cols-2 gap-x-4 gap-y-10 md:grid-cols-3 xl:grid-cols-4"
    >
      <p className="sr-only" role="status">
        Searching
      </p>
      {[0, 1, 2, 3].map((key) => (
        <Skeleton key={key} shape="block" className="aspect-[4/5]" />
      ))}
    </div>
  );
}

export default function SearchPage(props: SearchProps): ReactNode {
  return (
    <main id="main" className="mx-auto flex max-w-7xl flex-col gap-10 px-6 pt-6 pb-10 sm:pb-14">
      <h1 className="text-4xl sm:text-5xl">Search</h1>
      <search>
        <form action="/search" method="get" className="flex max-w-xl items-end gap-3">
          <label htmlFor="search-page-query" className="sr-only">
            Search the collection
          </label>
          <input
            id="search-page-query"
            type="search"
            name="q"
            required
            minLength={2}
            maxLength={100}
            placeholder="Silk, noir, paisley…"
            className="min-h-11 flex-1 border-b border-border-strong bg-transparent px-1 text-lg"
          />
          <button type="submit" className="label-caps min-h-11 px-4">
            Search
          </button>
        </form>
      </search>
      <Suspense fallback={<ResultsLoading />}>
        <Results searchParams={props.searchParams} />
      </Suspense>
    </main>
  );
}
