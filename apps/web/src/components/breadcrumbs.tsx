import Link from "next/link";
import type { ReactNode } from "react";

import { env } from "@/env";
import { storefrontHref } from "@/lib/routes";
import { breadcrumbList } from "@/lib/seo";

import { JsonLd } from "./json-ld.tsx";

export interface Crumb {
  readonly name: string;
  readonly path: string;
}

/** Visible trail plus its BreadcrumbList structured data; the last crumb is the page. */
export function Breadcrumbs({ crumbs }: { readonly crumbs: readonly Crumb[] }): ReactNode {
  return (
    <>
      <nav aria-label="Breadcrumb" className="text-sm text-fg-muted">
        <ol className="flex flex-wrap items-center gap-x-2 gap-y-1">
          {crumbs.map((crumb, index) => {
            const last = index === crumbs.length - 1;
            const href = storefrontHref(crumb.path);
            return (
              <li key={crumb.path} className="flex items-center gap-2">
                {last ? (
                  <span aria-current="page" className="text-fg">
                    {crumb.name}
                  </span>
                ) : (
                  <>
                    <Link href={href} className="text-fg-muted">
                      {crumb.name}
                    </Link>
                    <span aria-hidden="true">/</span>
                  </>
                )}
              </li>
            );
          })}
        </ol>
      </nav>
      <JsonLd data={breadcrumbList(env.SITE_URL, crumbs)} />
    </>
  );
}
