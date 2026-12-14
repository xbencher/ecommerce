import type { ReactNode } from "react";

import { Breadcrumbs, type Crumb } from "@/components/breadcrumbs";
import { RichText } from "@/components/rich-text";
import type { PublicPage } from "@/lib/content";
import { longDate } from "@/lib/format";

/** A CMS page or journal post: title, optional date line and the Markdown body as nodes. */
export function Article({
  page,
  crumbs,
  dated,
}: {
  readonly page: PublicPage;
  readonly crumbs: readonly Crumb[];
  readonly dated: boolean;
}): ReactNode {
  return (
    <main id="main" className="mx-auto flex max-w-3xl flex-col gap-10 px-6 pt-6 pb-10 sm:pb-14">
      <Breadcrumbs crumbs={crumbs} />
      <article className="flex flex-col gap-8">
        <header className="flex flex-col gap-4">
          {dated ? (
            <p className="label-caps text-fg-muted">
              <time dateTime={page.published_at}>{longDate(page.published_at)}</time>
            </p>
          ) : null}
          <h1 className="text-4xl sm:text-5xl">{page.title}</h1>
          {page.excerpt.trim() === "" ? null : (
            <p className="text-lg text-fg-muted">{page.excerpt}</p>
          )}
        </header>
        <RichText nodes={page.body} className="flex flex-col gap-5 text-lg leading-relaxed" />
      </article>
    </main>
  );
}
