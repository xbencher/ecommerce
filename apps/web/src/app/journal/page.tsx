import { Skeleton } from "@repo/ui";
import type { Metadata } from "next";
import Link from "next/link";
import { notFound } from "next/navigation";
import { Suspense, type ReactNode } from "react";

import { Pagination } from "@/components/pagination";
import { env } from "@/env";
import { getJournal } from "@/lib/content";
import { longDate } from "@/lib/format";
import { storefrontHref } from "@/lib/routes";

export const metadata: Metadata = {
  title: "Journal",
  description: `Notes from the ${env.BRAND_NAME} atelier: materials, craft and caring for what you own.`,
  alternates: { canonical: "/journal" },
};

type SearchParams = Record<string, string | string[] | undefined>;

/** A page number from the address bar: 1 when absent, null when it is not a page number. */
function pageNumber(raw: string | string[] | undefined): number | null {
  if (raw === undefined) return 1;
  if (typeof raw !== "string" || !/^[1-9][0-9]{0,3}$/.test(raw)) return null;
  return Number(raw);
}

async function Posts({
  searchParams,
}: {
  readonly searchParams: Promise<SearchParams>;
}): Promise<ReactNode> {
  const page = pageNumber((await searchParams)["page"]);
  if (page === null) notFound();
  const journal = await getJournal(page);
  if (journal.posts.length === 0) {
    if (page > 1) notFound();
    return (
      <p className="text-lg text-fg-muted">
        The first entries are being written. Please visit again soon.
      </p>
    );
  }
  return (
    <>
      <ul className="flex flex-col divide-y divide-border border-y border-border">
        {journal.posts.map((post) => (
          <li key={post.url}>
            <Link
              href={storefrontHref(post.url)}
              className="group flex flex-col gap-2 py-8 text-fg no-underline"
            >
              <time dateTime={post.published_at} className="label-caps text-fg-muted">
                {longDate(post.published_at)}
              </time>
              <span className="font-display text-3xl uppercase group-hover:underline group-hover:underline-offset-4">
                {post.title}
              </span>
              {post.excerpt.trim() === "" ? null : (
                <span className="text-fg-muted">{post.excerpt}</span>
              )}
            </Link>
          </li>
        ))}
      </ul>
      <Pagination
        page={journal.page}
        pages={journal.pages}
        href={(target) => (target === 1 ? "/journal" : `/journal?page=${String(target)}`)}
      />
    </>
  );
}

function PostsLoading(): ReactNode {
  return (
    <div aria-busy="true" className="flex flex-col gap-8">
      <p className="sr-only" role="status">
        Loading the journal
      </p>
      {[0, 1, 2].map((key) => (
        <Skeleton key={key} className="h-24 w-full" />
      ))}
    </div>
  );
}

export default function JournalRoute({
  searchParams,
}: {
  readonly searchParams: Promise<SearchParams>;
}): ReactNode {
  return (
    <main id="main" className="mx-auto flex max-w-3xl flex-col gap-10 px-6 py-10 sm:py-14">
      <header className="flex flex-col gap-4">
        <h1 className="text-4xl sm:text-5xl">Journal</h1>
        <p className="text-lg text-fg-muted">Notes from the atelier: materials, craft and care.</p>
      </header>
      <Suspense fallback={<PostsLoading />}>
        <Posts searchParams={searchParams} />
      </Suspense>
    </main>
  );
}
