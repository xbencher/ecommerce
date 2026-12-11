import Link from "next/link";
import type { ReactNode } from "react";

import { storefrontHref } from "@/lib/routes";

export interface PaginationProps {
  readonly page: number;
  readonly pages: number;
  /** The URL of a given page. */
  readonly href: (page: number) => string;
}

const linkClass =
  "inline-flex min-h-11 min-w-11 items-center justify-center px-4 text-fg no-underline";

/** Previous / next with the position in between; hidden when everything fits on one page. */
export function Pagination({ page, pages, href }: PaginationProps): ReactNode {
  if (pages <= 1) return null;
  return (
    <nav
      aria-label="Pagination"
      className="flex items-center justify-center gap-4 border-t border-border pt-8"
    >
      {page > 1 ? (
        <Link href={storefrontHref(href(page - 1))} className={linkClass}>
          <span aria-hidden="true">←</span>&nbsp;Previous
        </Link>
      ) : null}
      <p className="text-sm text-fg-muted">
        Page {page} of {pages}
      </p>
      {page < pages ? (
        <Link href={storefrontHref(href(page + 1))} className={linkClass}>
          Next&nbsp;<span aria-hidden="true">→</span>
        </Link>
      ) : null}
    </nav>
  );
}
